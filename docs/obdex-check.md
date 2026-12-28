# Check of the fault code descriptions

The descriptions in `src/motordoktor/data/codes.json` are made from [OBDex](https://github.com/foerbsnavi/OBDex),
version `9ba1ffa` of 2026-11-07 (CC0 1.0), with `tools/make_code_texts.py`. On 2026-12-28 a
sample of 59 codes was compared with the sources that OBDex gives for them: mostly technical bulletins at
NHTSA, and what GM and Ford have told the authorities about how their cars test themselves.

Approved by the owner on 2026-12-28.

## Found in a source, with the same meaning (57)

At most three of the sources are listed for each code. The titles are those the program shows.

| Code | Title in the program | Found in |
|---|---|---|
| `P0087` | Fuel Rail/System Pressure - Too Low | [MC-10111455-9999](https://static.nhtsa.gov/odi/tsbs/2015/MC-10111455-9999.pdf), [fordobd2012](https://www.newtonnet.co.uk/fiesta/fordobd2012.pdf), [2001file9](https://gsi.ext.gm.com/gmspo/mode6/pdf/2001/2001file9.pdf) |
| `P0088` | Fuel Rail/System Pressure - Too High | [fordobd2012](https://www.newtonnet.co.uk/fiesta/fordobd2012.pdf), [2001file9](https://gsi.ext.gm.com/gmspo/mode6/pdf/2001/2001file9.pdf) |
| `P0093` | Fuel System Leak Detected - Large Leak | [2001file9](https://gsi.ext.gm.com/gmspo/mode6/pdf/2001/2001file9.pdf) |
| `P0101` | Mass or Volume Air Flow Sensor A Circuit Range/Performance | [18OBDG03A Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2018/18OBDG03A%20Engine%20Diagnostics.pdf), [18OBDG04 Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2018/18OBDG04%20Engine%20Diagnostics.pdf), [MC-10191214-9999](https://static.nhtsa.gov/odi/tsbs/2021/MC-10191214-9999.pdf) |
| `P0102` | Mass or Volume Air Flow Sensor A Circuit Low | [18OBDG03A Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2018/18OBDG03A%20Engine%20Diagnostics.pdf), [18OBDG04 Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2018/18OBDG04%20Engine%20Diagnostics.pdf), [fordobd2012](https://www.newtonnet.co.uk/fiesta/fordobd2012.pdf) |
| `P0106` | Manifold Absolute Pressure/Barometric Pressure Sensor Circuit Range/Performance | [18OBDG03A Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2018/18OBDG03A%20Engine%20Diagnostics.pdf), [fordobd2012](https://www.newtonnet.co.uk/fiesta/fordobd2012.pdf), [18OBDG04 Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2018/18OBDG04%20Engine%20Diagnostics.pdf) |
| `P0113` | Intake Air Temperature Sensor 1 Circuit High Bank 1 | [fordobd2012](https://www.newtonnet.co.uk/fiesta/fordobd2012.pdf), [MC-10120527-9999](https://static.nhtsa.gov/odi/tsbs/2016/MC-10120527-9999.pdf), [18OBDG04 Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2018/18OBDG04%20Engine%20Diagnostics.pdf) |
| `P0117` | Engine Coolant Temperature Sensor 1 Circuit Low | [M113155120114600USA.htm](https://mitsubishitechinfo.com/data/GS41/2009/13/HTML/M113155120114600USA.htm), [18OBDG04 Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2018/18OBDG04%20Engine%20Diagnostics.pdf) |
| `P0128` | Coolant Thermostat (Coolant Temperature Below Thermostat Regulating Temperature) | [fordobd2012](https://www.newtonnet.co.uk/fiesta/fordobd2012.pdf), [18OBDG04 Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2018/18OBDG04%20Engine%20Diagnostics.pdf) |
| `P0171` | System Too Lean Bank 1 | [18OBDG03A Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2018/18OBDG03A%20Engine%20Diagnostics.pdf), [19OBDG03A Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2019/19OBDG03A%20Diagnostics.pdf), [MC-10114925-9999](https://static.nhtsa.gov/odi/tsbs/2015/MC-10114925-9999.pdf) |
| `P0191` | Fuel Rail Pressure Sensor A Circuit Range/Performance | [18OBDG03A Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2018/18OBDG03A%20Engine%20Diagnostics.pdf), [14OBDG10 Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2014/14OBDG10%20Engine%20Diagnostics.pdf), [18OBDG04 Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2018/18OBDG04%20Engine%20Diagnostics.pdf) |
| `P0201` | Cylinder 1 Injector A Circuit/Open | [Roush_CleanTech _Diagnostics_Manual-DA_8.5.18](https://www.roushcleantech.com/wp-content/uploads/sites/all/themes/roushcleantech/pdf/diagnosticmanuals/Roush_CleanTech%20_Diagnostics_Manual-DA_8.5.18.pdf), [18OBDG03A Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2018/18OBDG03A%20Engine%20Diagnostics.pdf), [18OBDG04 Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2018/18OBDG04%20Engine%20Diagnostics.pdf) |
| `P0234` | Turbocharger/Supercharger A Overboost Condition | [14OBDG10 Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2014/14OBDG10%20Engine%20Diagnostics.pdf), [MC-10144842-9999](https://static.nhtsa.gov/odi/tsbs/2015/MC-10144842-9999.pdf), [18OBDG03A Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2018/18OBDG03A%20Engine%20Diagnostics.pdf) |
| `P0236` | Turbocharger/Supercharger Boost Sensor A Circuit Range/Performance | [MC-10120170-9999](https://static.nhtsa.gov/odi/tsbs/2014/MC-10120170-9999.pdf), [18OBDG03A Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2018/18OBDG03A%20Engine%20Diagnostics.pdf) |
| `P0299` | Turbocharger/Supercharger A Underboost Condition | [14OBDG10 Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2014/14OBDG10%20Engine%20Diagnostics.pdf), [MC-10119938-9999](https://static.nhtsa.gov/odi/tsbs/2015/MC-10119938-9999.pdf), [18OBDG03A Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2018/18OBDG03A%20Engine%20Diagnostics.pdf) |
| `P0300` | Random/Multiple Cylinder Misfire Detected | [18OBDG03A Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2018/18OBDG03A%20Engine%20Diagnostics.pdf), [SB-10084296-2280](https://static.nhtsa.gov/odi/tsbs/2016/SB-10084296-2280.pdf), [fordobd2012](https://www.newtonnet.co.uk/fiesta/fordobd2012.pdf) |
| `P0335` | Crankshaft Position Sensor A Circuit | [18OBDG03A Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2018/18OBDG03A%20Engine%20Diagnostics.pdf), [18OBDG04 Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2018/18OBDG04%20Engine%20Diagnostics.pdf), [14OBDG10 Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2014/14OBDG10%20Engine%20Diagnostics.pdf) |
| `P0340` | Camshaft Position Sensor A Circuit Bank 1 or Single Sensor | [18OBDG03A Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2018/18OBDG03A%20Engine%20Diagnostics.pdf), [18OBDG04 Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2018/18OBDG04%20Engine%20Diagnostics.pdf), [14OBDG10 Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2014/14OBDG10%20Engine%20Diagnostics.pdf) |
| `P0380` | Glow Plug/Heater Circuit A | [2001file9](https://gsi.ext.gm.com/gmspo/mode6/pdf/2001/2001file9.pdf) (not in its own sources, but in these) |
| `P0381` | Glow Plug/Heater Indicator Control Circuit/Open | [18OBDG04 Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2018/18OBDG04%20Engine%20Diagnostics.pdf), [15OBDG04 Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2015/15OBDG04%20Engine%20Diagnostics.pdf), [14OBDG10 Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2014/14OBDG10%20Engine%20Diagnostics.pdf) |
| `P0401` | EGR A Flow Insufficient Detected | [2004file4](https://gsi.ext.gm.com/gmspo/mode6/pdf/2004/2004file4.pdf), [fordobd2012](https://www.newtonnet.co.uk/fiesta/fordobd2012.pdf), [18OBDG04 Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2018/18OBDG04%20Engine%20Diagnostics.pdf) |
| `P0402` | EGR A Flow Excessive Detected | [14OBDG10 Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2014/14OBDG10%20Engine%20Diagnostics.pdf), [fordobd2012](https://www.newtonnet.co.uk/fiesta/fordobd2012.pdf) |
| `P0403` | EGR A Control Circuit/Open | [18OBDG04 Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2018/18OBDG04%20Engine%20Diagnostics.pdf), [fordobd2012](https://www.newtonnet.co.uk/fiesta/fordobd2012.pdf), [2004file4](https://gsi.ext.gm.com/gmspo/mode6/pdf/2004/2004file4.pdf) |
| `P0404` | EGR A Control Circuit Range/Performance | [18OBDG04 Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2018/18OBDG04%20Engine%20Diagnostics.pdf), [2004file4](https://gsi.ext.gm.com/gmspo/mode6/pdf/2004/2004file4.pdf) |
| `P0405` | EGR Sensor A Circuit Low | [18OBDG04 Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2018/18OBDG04%20Engine%20Diagnostics.pdf), [fordobd2012](https://www.newtonnet.co.uk/fiesta/fordobd2012.pdf) |
| `P0420` | Catalyst System Efficiency Below Threshold Bank 1 | [18OBDG03A Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2018/18OBDG03A%20Engine%20Diagnostics.pdf), [14OBDG10 Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2014/14OBDG10%20Engine%20Diagnostics.pdf), [fordobd2012](https://www.newtonnet.co.uk/fiesta/fordobd2012.pdf) |
| `P0471` | Exhaust Pressure Sensor A Circuit Range/Performance | [MC-10230318-9999](https://static.nhtsa.gov/odi/tsbs/2022/MC-10230318-9999.pdf), [MC-10188740-9999](https://static.nhtsa.gov/odi/tsbs/2021/MC-10188740-9999.pdf), [MC-10164427-0001](https://static.nhtsa.gov/odi/tsbs/2019/MC-10164427-0001.pdf) |
| `P0489` | EGR A Control Circuit Low | [14OBDG10 Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2014/14OBDG10%20Engine%20Diagnostics.pdf), [16OBDG04 Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2016/16OBDG04%20Engine%20Diagnostics.pdf) |
| `P0500` | Vehicle Speed Sensor A Circuit | [fordobd2012](https://www.newtonnet.co.uk/fiesta/fordobd2012.pdf), [2004file1](https://gsi.ext.gm.com/gmspo/mode6/pdf/2004/2004file1.pdf) |
| `P0544` | Exhaust Gas Temperature Sensor Circuit Bank 1 Sensor 1 | [MC-11001018-0002](https://static.nhtsa.gov/odi/tsbs/2024/MC-11001018-0002.pdf), [MC-10074004-2280](https://static.nhtsa.gov/odi/tsbs/2014/MC-10074004-2280.pdf) (not in its own sources, but in these) |
| `P0562` | System Voltage Low | [18OBDG03A Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2018/18OBDG03A%20Engine%20Diagnostics.pdf), [16OBDG04 Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2016/16OBDG04%20Engine%20Diagnostics.pdf), [Roush_CleanTech _Diagnostics_Manual-DA_8.5.18](https://www.roushcleantech.com/wp-content/uploads/sites/all/themes/roushcleantech/pdf/diagnosticmanuals/Roush_CleanTech%20_Diagnostics_Manual-DA_8.5.18.pdf) |
| `P0606` | Control Module Processor | [SB-10067161-5290](https://static.nhtsa.gov/odi/tsbs/2014/SB-10067161-5290.pdf), [SB-10063344-0335](https://static.nhtsa.gov/odi/tsbs/2013/SB-10063344-0335.pdf), [MC-11013257-0001](https://static.nhtsa.gov/odi/tsbs/2025/MC-11013257-0001.pdf) |
| `P0627` | Fuel Pump A Control Circuit/Open | [14OBDG10 Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2014/14OBDG10%20Engine%20Diagnostics.pdf), [fordobd2012](https://www.newtonnet.co.uk/fiesta/fordobd2012.pdf), [18OBDG03A Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2018/18OBDG03A%20Engine%20Diagnostics.pdf) |
| `P0671` | Cylinder 1 Glow Plug Circuit/Open | [25OBDG04A](https://gsi.ext.gm.com/gmspo/mode6/pdf/2025/25OBDG04A.pdf), [18OBDG04 Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2018/18OBDG04%20Engine%20Diagnostics.pdf), [2004file9](https://gsi.ext.gm.com/gmspo/mode6/pdf/2004/2004file9.pdf) |
| `P0700` | Transmission Control System (MIL Request) | [18OBDG03A Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2018/18OBDG03A%20Engine%20Diagnostics.pdf), [2006file4](https://gsi.ext.gm.com/gmspo/mode6/pdf/2006/2006file4.pdf) |
| `P2002` | Diesel Particulate Filter Efficiency Below Threshold (Bank 1) | [09OBDG01 DURAMAX Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2009/09OBDG01%20DURAMAX%20Engine%20Diagnostics.pdf), [14OBDG04 Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2014/14OBDG04%20Engine%20Diagnostics.pdf), [MC-10246536-9999](https://static.nhtsa.gov/odi/tsbs/2015/MC-10246536-9999.pdf) |
| `P2031` | Exhaust Gas Temperature Sensor Circuit (Bank 1 Sensor 2) | [MC-10175319-0001](https://static.nhtsa.gov/odi/tsbs/2020/MC-10175319-0001.pdf), [MC-11001018-0002](https://static.nhtsa.gov/odi/tsbs/2024/MC-11001018-0002.pdf) |
| `P204F` | Reductant System Performance (Bank 1) | [14OBDG10 Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2014/14OBDG10%20Engine%20Diagnostics.pdf), [14OBDG04 Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2014/14OBDG04%20Engine%20Diagnostics.pdf), [MC-10220589-9999](https://static.nhtsa.gov/odi/tsbs/2021/MC-10220589-9999.pdf) |
| `P20EE` | SCR NOx Catalyst Efficiency Below Threshold (Bank 1) | [MC-10148682-9999](https://static.nhtsa.gov/odi/tsbs/2015/MC-10148682-9999.pdf), [MC-10140170-9999](https://static.nhtsa.gov/odi/tsbs/2016/MC-10140170-9999.pdf), [18OBDG04 Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2018/18OBDG04%20Engine%20Diagnostics.pdf) |
| `P2100` | Throttle Actuator A Control Motor Circuit/Open | [fordobd2012](https://www.newtonnet.co.uk/fiesta/fordobd2012.pdf), [23OBDG07](https://gsi.ext.gm.com/gmspo/mode6/pdf/2023/23OBDG07.pdf), [MC-10199822-0001](https://static.nhtsa.gov/odi/tsbs/2021/MC-10199822-0001.pdf) |
| `P2135` | Throttle/Pedal Position Sensor/Switch A/B Voltage Correlation | [07_GRP12_All Engines](https://gsi.ext.gm.com/gmspo/mode6/pdf/2007/07_GRP12_All%20Engines.pdf), [MC-10237505-0001](https://static.nhtsa.gov/odi/tsbs/2023/MC-10237505-0001.pdf), [MC-10202255-0001](https://static.nhtsa.gov/odi/tsbs/2021/MC-10202255-0001.pdf) |
| `P2146` | Fuel Injector Group A Supply Voltage Circuit/Open | [MC-10119356-9999](https://static.nhtsa.gov/odi/tsbs/2014/MC-10119356-9999.pdf), [MC-10074004-2280](https://static.nhtsa.gov/odi/tsbs/2014/MC-10074004-2280.pdf), [09OBDG01 DURAMAX Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2009/09OBDG01%20DURAMAX%20Engine%20Diagnostics.pdf) |
| `P2195` | O2 Sensor Signal Biased/Stuck Lean (Bank 1, Sensor 1) | [2005file14](https://gsi.ext.gm.com/gmspo/mode6/pdf/2005/2005file14.pdf), [MC-10115945-9999](https://static.nhtsa.gov/odi/tsbs/2017/MC-10115945-9999.pdf) |
| `P2263` | Turbocharger/Supercharger A Boost System Performance | [14OBDG04 Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2014/14OBDG04%20Engine%20Diagnostics.pdf), [MC-10246536-9999](https://static.nhtsa.gov/odi/tsbs/2015/MC-10246536-9999.pdf), [18OBDG04 Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2018/18OBDG04%20Engine%20Diagnostics.pdf) |
| `P242F` | Particulate Filter Restriction - Ash Accumulation (Bank 1) | [MC-10140169-9999](https://static.nhtsa.gov/odi/tsbs/2016/MC-10140169-9999.pdf), [DTCList_EMRL1_MainECU_EN](https://serdia.deutz.com/fileadmin/contents/serdia/DTCList_EMRL1_MainECU_EN.pdf) |
| `P2452` | Diesel Particulate Filter Pressure Sensor A Circuit | [18OBDG04 Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2018/18OBDG04%20Engine%20Diagnostics.pdf), [SB-10065349-6903](https://static.nhtsa.gov/odi/tsbs/2013/SB-10065349-6903.pdf) |
| `P2453` | Diesel Particulate Filter Pressure Sensor A Circuit Range/Performance | [09OBDG01 DURAMAX Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2009/09OBDG01%20DURAMAX%20Engine%20Diagnostics.pdf), [SB-10065349-6903](https://static.nhtsa.gov/odi/tsbs/2013/SB-10065349-6903.pdf), [14OBDG04 Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2014/14OBDG04%20Engine%20Diagnostics.pdf) |
| `P2454` | Diesel Particulate Filter Pressure Sensor A Circuit Low | [SB-10065349-6903](https://static.nhtsa.gov/odi/tsbs/2013/SB-10065349-6903.pdf), [MC-10150621-9999](https://static.nhtsa.gov/odi/tsbs/2015/MC-10150621-9999.pdf), [18OBDG04 Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2018/18OBDG04%20Engine%20Diagnostics.pdf) |
| `P2458` | Diesel Particulate Filter Regeneration Duration | [MC-10125823-9999](https://static.nhtsa.gov/odi/tsbs/2013/MC-10125823-9999.pdf) |
| `P2459` | Diesel Particulate Filter Regeneration Frequency | [14OBDG04 Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2014/14OBDG04%20Engine%20Diagnostics.pdf), [18OBDG04 Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2018/18OBDG04%20Engine%20Diagnostics.pdf), [MC-11009479-0001](https://static.nhtsa.gov/odi/tsbs/2024/MC-11009479-0001.pdf) |
| `P2463` | Diesel Particulate Filter Restriction - Soot Accumulation (Bank 1) | [09OBDG01 DURAMAX Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2009/09OBDG01%20DURAMAX%20Engine%20Diagnostics.pdf), [14OBDG04 Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2014/14OBDG04%20Engine%20Diagnostics.pdf), [MC-10135226-9999](https://static.nhtsa.gov/odi/tsbs/2014/MC-10135226-9999.pdf) |
| `P3400` | Cylinder Deactivation System Bank 1 | [19OBDG03A Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2019/19OBDG03A%20Diagnostics.pdf), [MC-10180714-0001](https://static.nhtsa.gov/odi/tsbs/2020/MC-10180714-0001.pdf), [MC-11013168-0001](https://static.nhtsa.gov/odi/tsbs/2025/MC-11013168-0001.pdf) |
| `U0001` | High Speed CAN Communication Bus | [2006file10](https://gsi.ext.gm.com/gmspo/mode6/pdf/2006/2006file10.pdf), [MC-10243138-9999](https://static.nhtsa.gov/odi/tsbs/2023/MC-10243138-9999.pdf), [MC-10229758-9999](https://static.nhtsa.gov/odi/tsbs/2022/MC-10229758-9999.pdf) |
| `U0073` | Control Module Communication Bus A Off | [19OBDG03A Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2019/19OBDG03A%20Diagnostics.pdf), [MC-10113715-9999](https://static.nhtsa.gov/odi/tsbs/2015/MC-10113715-9999.pdf), [MC-10165919-9999](https://static.nhtsa.gov/odi/tsbs/2019/MC-10165919-9999.pdf) |
| `U0100` | Lost Communication With ECM/PCM A | [19OBDG03B Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2019/19OBDG03B%20Diagnostics.pdf), [16OBDG07A Engine Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2016/16OBDG07A%20Engine%20Diagnostics.pdf), [MC-10113715-9999](https://static.nhtsa.gov/odi/tsbs/2015/MC-10113715-9999.pdf) |
| `U0101` | Lost Communication With TCM | [19OBDG03B Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2019/19OBDG03B%20Diagnostics.pdf), [fordobd2012](https://www.newtonnet.co.uk/fiesta/fordobd2012.pdf), [MC-10113715-9999](https://static.nhtsa.gov/odi/tsbs/2015/MC-10113715-9999.pdf) |
| `U0121` | Lost Communication With Anti-Lock Brake System (ABS) Control Module A | [19OBDG03B Diagnostics](https://gsi.ext.gm.com/gmspo/mode6/pdf/2019/19OBDG03B%20Diagnostics.pdf), [MC-11028759-0001](https://static.nhtsa.gov/odi/tsbs/2026/MC-11028759-0001.pdf), [MC-10222946-9999](https://static.nhtsa.gov/odi/tsbs/2022/MC-10222946-9999.pdf) |

## Not confirmed, and left out of the program (2)

| Code | Title in OBDex | Why |
|---|---|---|
| `P2262` | Turbocharger/Supercharger Boost Pressure A Not Detected - Mechanical | Two documents name the code, but do not say this |
| `P246C` | Particulate Filter Restriction - Forced Limited Power (Bank 1) | Two of its sources name the code, but not "forced limited power" |

They are shown as unknown.

## What the check does not show

- Only the sample was compared with sources, not all 8,407 codes.
- The titles were compared by reading the lines around each code. Of the longer explanations, only
  some were read, and causes and symptoms were not compared with sources. The program calls causes possible causes.
- Five Ford pages refused to be downloaded, and the Saab workshop pages are closed. They could not be
  checked.
- SAE J2012, the standard itself, must be bought and was not used.
- The ranges that belong to the makers (`P1`, `P30`-`P33`, and `B`, `C` and `U` with 1 or 2 as the
  first digit) are general knowledge about the standard. Only parts of them could be confirmed in
  open sources.

## What is left out of OBDex

- Everything that names a maker, model, engine or limit. Most descriptions in OBDex do, and some say
  what the code means on one make only.
- All chassis and body codes (`C` and `B`): OBDex says that many are in no public list, and makers
  use them differently.
- `U3`, and codes without a defined meaning.
