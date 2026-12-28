# Changelog

## 0.7.0

- Fault codes are explained, with possible causes and symptoms. The texts are in English, and only say
  what a code means in general. They are from OBDex (CC0), and a sample was checked against sources.
- Codes that each maker defines are marked as manufacturer-specific, and codes without a reliable
  description as unknown. The program never guesses.
- Write your own description of a code. It belongs to one car, and is never shown for another.
- Reads the engine warning light, the self-tests, and the freeze frame: what the car measured when it
  stored a code. They are saved in the history together with the codes.
- Going back to 0.6.0 keeps cars and history. What is new in 0.7.0 is not shown there, but is left
  untouched and shown again after updating.

## 0.6.0

- Saved cars, with name, make, model, year, engine, registration number, VIN and notes. They can also
  be added without a car connected.
- The connected car is recognised by its VIN. If the VIN is new and could belong to
  a car you have, or cannot be read, the program asks before anything is read.
- The connected car is marked with ● in the lists. Connecting does not change what you are looking at.
- Every reading of fault codes is saved in the car's history, with the mileage if you enter it. The
  VIN is checked again before and after each reading, and nothing is saved if it does not match.
- The demo and replays are never saved in the history.
- Warns if the computer's clock is earlier than when something was last saved.
- Cars, history and settings are backed up automatically before every update from this version on.
- Going back to 0.5.0 leaves cars and history untouched. They are shown again after updating.

## 0.5.0

- Connect to a USB adapter. The adapter and its speed are found automatically. Not yet tested with a
  real adapter or a real car.
- Read pending and permanent fault codes, in addition to the stored ones.
- A page about the car: adapter, battery voltage, protocol, VIN and supported values.
- Asks a few times if the car does not answer, and keeps what was read if the connection is lost.
- Explains CAN ERROR, a port that is in use or not accessible, and an adapter taken by brltty.

## 0.4.0

- A list of all communication logs.
- Replay a log or a report, as if the car was connected. Always marked REPLAY.
- Problem reports in one file, for example on a USB drive: complete, for your own computer, or
  anonymised, with the VIN replaced or removed in every form.

## 0.3.6 (2026-12-28)

- Tests that updating still works after a version that failed. Nothing else is new.
- 0.3.5 was a deliberately broken test version, and has been removed.

## 0.3.4 (2026-12-28)

- The first version published on GitHub. Tests updating from there. Nothing else is new.

## 0.3.0

- Update from GitHub or from a file, for example on a USB drive. Only signed updates are accepted.
- Go back to the previous version.
- The launcher returns to the previous version by itself if a new one does not start.
- Needs a new installation package (`.deb`), because the launcher has changed.

## 0.2.0

- Demo mode with a made-up car, always marked DEMO.
- The version number is shown in the settings.
- A launcher that unpacks and starts the right version, and explains it if the program stops.
- An installation package (`.deb`) for Ubuntu, Mint and Debian, built in a fixed environment, with a
  menu entry and access to common USB adapters. The licences of everything in it are included.

## 0.1.0

- Read stored fault codes from an emulated car, sorted by control unit.
- A safety gate lets only approved, read-only requests through.
- Everything sent and received is written to a communication log.
- Norwegian and English, dark and light mode.
- Set up the project: licence, private-data check, development environment and automatic tests.
