import numpy as np
import scipy.io.wavfile as wav
from scipy.signal import butter, lfilter

def simulate_pll_fm(input_wav_path, output_wav_path):
    # 1. Load Audio File Input
    # If you don't have a file, you can mock one using:
    # fs = 44100; t = np.linspace(0, 1, fs); audio = 0.5 * np.sin(2 * np.pi * 440 * t)
    fs, audio = wav.read(input_wav_path)
    
    # Ensure audio is mono and normalized between -1.0 and 1.0
    if len(audio.shape) > 1:
        audio = audio[:, 0]
    audio = audio.astype(np.float32)
    audio = audio / np.max(np.abs(audio)) if np.max(np.abs(audio)) > 0 else audio

    # 2. Emulate Low-Frequency Crystal Reference & RF Carrier Generation
    # We simulate a 100 kHz crystal reference, multiplied to a 1 MHz RF carrier
    f_xtal = 100000.0                       # 100 kHz crystal reference
    multiplier_factor = 10                  # Multiplied up to 1 MHz
    f_carrier = f_xtal * multiplier_factor  # 1 MHz Carrier Frequency
    
    # Upsample system clock to prevent aliasing during simulation
    # RF sampling rate must be at least twice the carrier frequency
    fs_rf = 4000000.0  # 4 MHz RF simulation sampling rate
    upsample_factor = int(fs_rf / fs)
    
    # Upsample audio signal to match RF simulation domain
    audio_rf = np.repeat(audio, upsample_factor)
    t_rf = np.arange(len(audio_rf)) / fs_rf

    # 3. FM Modulator
    kf = 50000.0  # Frequency deviation constant (Hz per Volt)
    # Integrate the message signal to compute instantaneous phase deviation
    phase_deviation = 2 * np.pi * kf * np.cumsum(audio_rf) / fs_rf
    carrier_phase = 2 * np.pi * f_carrier * t_rf
    fm_signal = np.cos(carrier_phase + phase_deviation)

    # 4. PLL Demodulator Simulation
    # Initialize variables for the digital loop
    vco_phase = 0.0
    integrator_state = 0.0
    
    # Loop filter gains (PI controller tailored for 4 MHz sampling)
    kp = 0.15   # Proportional gain
    ki = 0.01   # Integral gain
    
    control_voltage = np.zeros_like(fm_signal)

    # Digital Phase-Locked Loop processing
    for i in range(len(fm_signal)):
        # Phase Detector (Multiplier style)
        # VCO runs 90 degrees out of phase (-sin) to settle at zero when locked
        vco_out = -np.sin(vco_phase)
        phase_error = fm_signal[i] * vco_out
        
        # Loop Filter (Proportional + Integral)
        integrator_state += ki * phase_error
        v = (kp * phase_error) + integrator_state
        control_voltage[i] = v
        
        # Update VCO Frequency and Phase
        # The control voltage adjusts the VCO to match the incoming frequency
        vco_freq = f_carrier + (kf * v)
        vco_phase += 2 * np.pi * vco_freq / fs_rf

    # 5. Post-Processing: Downsampling and Low-Pass Filtering
    # Extract every Nth sample to bring it back to the original audio rate
    demodulated_raw = control_voltage[::upsample_factor]
    
    # Apply a low-pass Butterworth filter to clean up residual carrier noise
    nyquist = fs / 2.0
    b, a = butter(5, 15000.0 / nyquist, btype='low')  # 15 kHz audio ceiling
    audio_out = lfilter(b, a, demodulated_raw)
    
    # Normalize output audio volume before saving
    audio_out = audio_out / np.max(np.abs(audio_out))
    audio_out_int16 = (audio_out * 32767).astype(np.int16)

    # 6. Audio File Output
    wav.write(output_wav_path, fs, audio_out_int16)
    print(f"Success! Demodulated audio saved to: {output_wav_path}")

# Example execution usage:
# simulate_pll_fm("input_speech.wav", "output_demodulated.wav")
