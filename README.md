

- dump
- Raw IQ Dump sdr://68.227.147.245:5555
- https://github.com/kwakasa/sdr-web/tree/main/wasm-dsp
  - https://github.com/kwakasa/sdr-web/blob/main/wasm-dsp/src/fm_demod.rs
- sdr://68.227.147.245:5555
  - https://airspy.com/directory/
- https://rx.xv2da.com/#freq=97300000,mod=wfm,sql=-150
  - no iq available
  - OpenWebRX+ message log
    - ```
        Author: Marat Fayzullin | OpenWebRX documentation and support
        WebSocket opened to wss://rx.xv2da.com/ws/
        Server acknowledged WebSocket connection, OpenWebRX+ version: v1.2.113
        Audio stream is compressed.
        FFT stream is compressed.
      ```

- Can use airspy tools to dump raw iq
- https://github.com/Brico-Hams/bricohams-sdr
- https://www.receiverbook.de/
- http://websdr.org/
- https://github.com/pothosware/SoapyRemote
- 



```
* Analog 455 kHz Quadrature FM Demodulator for ngspice / libngspice
Vif if_in 0 PWL FILE="if_input.pwl"

* 1. Hard-limiting amplifier (removes AM noise before demodulation)
Blim if_lim 0 V = tanh(50 * V(if_in))

* 2. 90-degree phase-shift LC tank tuned to 455 kHz (w0 = 1/sqrt(L*C))
Ccouple if_lim quad_tank 2p
Ltank   quad_tank 0 100u
Ctank   quad_tank 0 1.223n
Rtank   quad_tank 0 10k

* 3. Analog Gilbert-cell / four-quadrant multiplier
Bmult mix_out 0 V = V(if_lim) * V(quad_tank)

* 4. RC Low-pass + de-emphasis filter to recover baseband audio
Rlp mix_out audio_out 10k
Clp audio_out 0 3.3n

.tran 200n 50m
.control
  run
  wrdata demod_audio.txt v(audio_out)
.endc
.end

```


```
import numpy as np

# Load interleaved Int16 IQ from OpenWebRX+
raw = np.fromfile("xv2da_iq.raw", dtype=np.int16)
I = raw[0::2] / 32768.0
Q = raw[1::2] / 32768.0

fs_iq = 48000          # Match OpenWebRX+ audio_rate (e.g., 12000 or 48000)
f_if = 455e3           # 455 kHz analog IF
fs_spice = 4.55e6      # 10x IF oversampling for clean analog simulation

# Upsample I and Q to SPICE simulation rate
t_iq = np.arange(len(I)) / fs_iq
t_spice = np.arange(0, t_iq[-1], 1.0 / fs_spice)
I_up = np.interp(t_spice, t_iq, I)
Q_up = np.interp(t_spice, t_iq, Q)

# Upconvert complex baseband I/Q to real 455 kHz IF signal
v_if = I_up * np.cos(2 * np.pi * f_if * t_spice) - Q_up * np.sin(2 * np.pi * f_if * t_spice)

# Export as space-separated (time, voltage) pairs for ngspice PWL source
np.savetxt("if_input.pwl", np.column_stack((t_spice, v_if)), fmt="%.9e %.6f")

```

```
import asyncio
import json
import websockets

URI = "wss://https://xv2da.com"
TARGET_FREQ = 97300000  # 97.3 MHz

async def dump_iq():
    async with websockets.connect(URI) as ws:
        # 1. OpenWebRX+ handshake
        await ws.send("SERVER DE CLIENT client=iq_dumper type=receiver")

        # 2. Switch to IQ mode and start DSP
        await ws.send(json.dumps({
            "type": "dspcontrol",
            "params": {
                "mod": "iq",
                "offset_freq": 0,
                "low_cut": -24000,
                "high_cut": 24000
            }
        }))
        await ws.send(json.dumps({"type": "dspcontrol", "action": "start"}))

        with open("xv2da_iq.raw", "wb") as f:
            while True:
                msg = await ws.recv()
                if isinstance(msg, str):
                    # Prints server config (check "audio_rate" here)
                    print("JSON:", msg)
                elif isinstance(msg, bytes) and msg[0] == 0x01:
                    # Strip 1-byte header; remaining bytes are interleaved Int16 I/Q
                    f.write(msg[1:])

asyncio.run(dump_iq())

```

```
class FMDemodProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.queue = [];
    this.prevI = 0;
    this.prevQ = 0;
    this.lpState = 0;
    this.iqSampleRate = 192000; // Update dynamically from OpenWebRX config message
    this.phaseAcc = 0;

    this.port.onmessage = (e) => {
      this.queue.push(e.data);
    };
  }

  process(inputs, outputs) {
    const out = outputs[0][0];
    if (!out) return true;

    const decimRatio = this.iqSampleRate / sampleRate; // e.g., 192000 / 48000 = 4
    const alpha = 0.25; // Simple 1-pole de-emphasis / LPF coefficient

    for (let i = 0; i < out.length; i++) {
      let audioSample = 0;

      // Consume enough IQ pairs to produce 1 output audio sample
      while (this.phaseAcc < decimRatio) {
        if (this.queue.length === 0) break;
        const buf = this.queue[0];
        if (!this.offset) this.offset = 0;

        const I = buf[this.offset] / 32768.0;
        const Q = buf[this.offset + 1] / 32768.0;
        this.offset += 2;

        if (this.offset >= buf.length) {
          this.queue.shift();
          this.offset = 0;
        }

        // Polar discriminator: angle( (I + jQ) * (prevI - j*prevQ) )
        const real = I * this.prevI + Q * this.prevQ;
        const imag = Q * this.prevI - I * this.prevQ;
        const demod = Math.atan2(imag, real) / Math.PI;

        this.prevI = I;
        this.prevQ = Q;

        // Low-pass / de-emphasis filter before decimation
        this.lpState += alpha * (demod - this.lpState);
        audioSample = this.lpState;
        this.phaseAcc += 1;
      }

      this.phaseAcc -= decimRatio;
      out[i] = audioSample * 0.5; // Output gain
    }
    return true;
  }
}

registerProcessor('fm-demod-processor', FMDemodProcessor);

```
```
const audioCtx = new AudioContext();
await audioCtx.audioWorklet.addModule('fm-demod-processor.js');
const fmNode = new AudioWorkletNode(audioCtx, 'fm-demod-processor');
fmNode.connect(audioCtx.destination);

const ws = new WebSocket('ws://YOUR_OPENWEBRX_HOST:8073/ws/');
ws.binaryType = 'arraybuffer';

ws.onopen = () => {
  ws.send('SERVER DE CLIENT client=web_fm_demod type=receiver');
  ws.send(JSON.stringify({
    type: 'dspcontrol',
    params: {
      mod: 'iq',
      offset_freq: 0,
      low_cut: -90000,
      high_cut: 90000
    }
  }));
  // Start DSP
  ws.send(JSON.stringify({ type: 'dspcontrol', action: 'start' }));
};

ws.onmessage = (event) => {
  if (typeof event.data === 'string') {
    // Parse server config JSON here to read exact `audio_rate` (e.g., 192000 or 48000)
    console.log('Server msg:', event.data);
    return;
  }

  const view = new Uint8Array(event.data);
  if (view[0] !== 0x01) return; // 0x01 = Audio/IQ channel

  // Strip 1-byte header -> Int16 interleaved [I, Q, I, Q...]
  const pcm16 = new Int16Array(event.data.slice(1));
  fmNode.port.postMessage(pcm16, [pcm16.buffer]);
};

```
