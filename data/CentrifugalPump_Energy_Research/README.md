# `data/CentrifugalPump_Energy_Research/` — Use Case 2 Centrifugal Pump Dataset

Laboratory centrifugal pump measurements collected across 4 shaft speeds (`700RPM`, `1000RPM`, `1150RPM`, `1300RPM`) and 3 valve openings (`Valve33`, `Valve66`, `Valve100`).

## Folder Structure
Each `<Speed>/<Speed>_Valve<Pct>/` folder contains:
- `*.tdms` *(Git LFS)* — High-rate NI LabVIEW TDMS vibration/sensor waveforms.
- Process CSV / text logs — Flow rate, suction/discharge pressure, shaft speed, and power readings.
- GUI screenshot(s) — Reference captures of the LabVIEW control panel.

## Known Dataset Notes
- `1150RPM_Valve33` contains a duplicate process log file.
- `1300RPM_Valve100` has a TDMS file named `1000RPM_Valve100_DataVTO.tdms` (verified by timestamp/metadata to belong to the 1300 RPM run).
- Suction throttling at `1300RPM` exhibits cavitation (`PT02 ≈ −0.991 bar`).
