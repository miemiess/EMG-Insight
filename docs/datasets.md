# EMG-Insight datasets

All three datasets record surface EMG (sEMG), but each pairs it with a different "answer". **The gesture data tell us what the person is doing, the finger-force data record how much force they actually used, and the fatigue data record how tired they felt at the time.** The figure, field examples and statistics on this page can be read directly in the repository; the download instructions at the end are for anyone who wants to retrain.

| Part | What was recorded | How one recording is stored | Size in this project's main experiments |
| --- | --- | --- | --- |
| C · UCI gestures | 8 EMG channels from a forearm armband, and the gesture class at every moment | Two gesture series per person, one labelled TXT per series | 36 people, 71 of 72 files used; recognise rest and five movements |
| D · putEMG-Force | 24 forearm EMG channels, 10 measured force channels, 4 command channels and an MVC reference | One CSV per trial type and session; some people were retested on another day | 44 people, 85 long-repetition trials used; predict ten continuous force channels |
| E · Zenodo self-perceived fatigue | 4 EMG channels from one upper arm, and the fatigue rating the participant gives as exercise proceeds | One EMG CSV and one separate rating CSV per person and trial | 13 people × 12 trials, 156 file pairs; predict three self-reported fatigue levels |

![Real recordings from the three datasets. Left: one EMG channel; right: gesture label, measured force and command, self-reported fatigue level.](images/dataset-signals.png)

*Each row shares its time axis. Top: the label switches to fist only at about 6.7 s, after EMG activity has already started; middle: the dashed line is the required force, the solid line the sensor reading; bottom: the EMG rises and falls with every repetition, while the rating steps up only at about 62 s and 121 s. File names of the three examples are given in each section. Fatigue EMG is converted from volts to microvolts. Recreate with `python docs/make_dataset_figure.py`.*

## C · UCI: recognising gestures from eight forearm channels

**What did participants do?** 36 people wore a MYO Thalmic armband with eight electrodes spaced evenly around the forearm. Each person performed two series of static gestures; in the protocol each gesture is held for about 3 s with a pause of about 3 s in between. Each TXT covers a sequence of gestures and their pauses, so one file already contains many label changes. [UCI dataset page and attribution · Krilova et al., CC BY 4.0](https://archive.ics.uci.edu/dataset/481/emg+data)

**How to read a row.** The rows below come from the first series of user 01, `01/1_raw_data_13-12_22.03.16.txt`, which is also the source of the top row of the figure. The original table has 10 tab-separated columns; only some channels are shown here. Time is in milliseconds and EMG keeps the file's raw values.

| `time` (ms) | `channel1` | `channel2` | `channel8` | `class` | Meaning of the row |
| ---: | ---: | ---: | ---: | ---: | --- |
| 1 | 0.00001 | −0.00002 | −0.00001 | 0 | An EMG reading at this moment; no gesture label |
| 6662 | −0.00011 | −0.00002 | −0.00001 | 2 | Labelled fist at 6.662 s |
| 6663 | 0.00014 | 0.00001 | 0.00006 | 2 | Still fist on the next row; the instantaneous readings have changed |

| Raw `class` | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Meaning | unlabelled | rest | fist | wrist flexion | wrist extension | radial deviation (toward the thumb) | ulnar deviation (toward the little finger) | extended palm |

**How rows become training samples.** Each window takes 200 consecutive rows of the eight channels, a `200 × 8` input, and moves forward by 100 rows. The six-class main experiment keeps only complete windows whose label is uniform, in 1–6, and free of time gaps longer than 20 ms. Class 7 forms clean windows only in the training group; class 0 and windows spanning two gestures are used separately to study "unknown" rejection. One TXT of user 34 is missing the label in its last line, so the main experiment skips that file and keeps the person's other recording. Time stamps may repeat, so the actual duration should be read from the `time` column. [Reading and windowing](../src/emginsight/gesture/README.md) (Chinese) · [Six-class experiment and rejection](../results/gesture/classification/report.md) (Chinese)

## D · putEMG-Force: estimating force from twenty-four channels

**What did participants do?** Participants applied force along prescribed trajectories while the device recorded forearm EMG and force-sensor readings. File names contain the user, trial type and recording time, for example `emg_force_03/emg_force-03-repeats_long-2018-05-11-11-22-53-467.csv`, the source of the middle row of the figure. The package also contains other trials such as `repeats_short` and `sequential`, and `bias` and `mvc` calibration recordings. The main experiment uses `repeats_long` (long repetitions) throughout. [Records and protocol used](../results/force/regression/report.md) (Chinese) · [Authors' description of file types](https://github.com/biolab-put/putemg-downloader)

**How to read a row.** The 40 columns of this CSV describe the same sampling moment, so nothing has to be aligned across files. The table lists representative values from the first data row.

| Raw field | Example value | Meaning and use |
| --- | --- | --- |
| First column, empty header | −0.091215 | Recording time (seconds, rounded here). It may start below zero; nominal sampling rate 5120 Hz |
| `EMG_1` … `EMG_24` | `EMG_1 = −5.0` | Raw EMG readings of the 24 electrodes, the model input |
| `FORCE_1` … `FORCE_10` | `FORCE_1 = −25.6` | Ten measured force-sensor readings, possibly with a negative offset. The report keeps the device's raw units; there is no newton calibration or one-to-one mapping of the ten columns to fingers |
| `FORCE_MVC` | 477.76 | The maximum voluntary contraction (MVC) reference of this recording, used to define relative force levels |
| `TRAJ_1` … `TRAJ_4` | all four 0 in this row | The four command groups participants were asked to follow. Measured force can be offset even when the command is 0 |

**The same data answer three questions.**

- **Continuous finger force.** Check that the first four seconds of the recording are rest and take each sensor's median force there as its zero. Windows are 1024 samples with a 512-sample step (about 200/100 ms); the input is `1024 × 24` samples, and the targets are the ten mean forces in the window, each minus its zero. Calibration windows are excluded from training and evaluation. [Measured and predicted force per window](../results/force/regression/example_predictions.csv)
- **Whole-hand force level.** Zero the measured force and correct drift, take the second-strongest of the ten readings and divide by `FORCE_MVC`. Cut-offs at 12.5% and 37.5% give the window labels rest, light and heavy. These labels are computed from the force sensors; at inference the model receives only EMG. [How the level labels are built](../results/force/levels/report.md) (Chinese)
- **Day-to-day change.** Pair the steady holds of the same person at the same level on two days and compare the force of the repeat day with the baseline day. One example is "one person, one level, the difference between two days"; the test has 9 people and 18 pairs. [Per person and level](../results/force/change/test_changes.csv)

Two index files are also provided. `records.txt` checks that all trial files are present; `putEMG-participants.csv` is the participant table with age, dominant hand and other background, used to describe the sample. The 85 long-repetition CSV files used by the project total about 35 GB (decimal); statistics from an early three-person trial read only checked the reading pipeline. [Reading and folder layout](../src/emginsight/force/README.md) (Chinese) · [Final split](../results/force/regression/metrics.json)

## E · Zenodo: pairing EMG with self-reported fatigue

**What did participants do?** 13 healthy adults each completed 12 trials of dynamic upper-limb exercise. A Delsys Trigno system recorded the biceps brachii and the anterior, middle and posterior deltoid. Over both arms this covers eight muscles; each trial records the four muscles on the side being exercised. Participants reported how tired they felt at the same time. The authors' `protocol.xlsx` describes movements, sides and sampling rates, `Metadata.xlsx` contains participants' physique and exercise habits, and `code.ipynb` demonstrates mean- and median-frequency calculations. [Cerqueira et al. · Zenodo v2, CC BY 4.0](https://zenodo.org/records/14182446)

**How to read one trial.** The bottom row of the figure comes from trial 5 of user 1, whose prime mover is the right biceps brachii. The two files below are paired by the same user and trial numbers and keep their own time axes.

| File and sampling rate | Real fields or values | How to read it |
| --- | --- | --- |
| `sEMG_data/subject_1/trial_5.csv`, 1259 Hz | The first column pair is `X [s]`, `R BICEPS BRACHII: EMG 1 [V]`. The first row is 0 s, 0.000024506 V | Each column pair gives one muscle's time in seconds and voltage. The other three pairs are the right deltoid heads. Columns are selected by muscle name |
| `self_perceived_fatigue_index/subject_1/Trial_5.csv`, 50 Hz | Columns `time,label`. 0 at 0.02 s, 1 from 62.42 s, 2 from about 120.98 s | 0 = not tired, 1 = transitioning, 2 = tired. This is a subjective level and can stay the same over many rows |

**Why rows cannot be joined by line number.** Ratings come every 0.02 s, during which the EMG has about 25 samples. For each EMG moment, the program takes the most recent rating that has already occurred; moments outside the rating range, or more than 0.04 s after the last rating, are invalid. Windows are 5036 samples with a 2518-sample step (about 4 s / 2 s), and only stretches with one valid level throughout are kept. For example, a window spanning 62.42 s contains two levels and is excluded. The four-muscle experiment's input is `5036 × 4` with one level per window; the single-channel comparison takes the prime mover of the protocol. [Pairing and windowing rules](../src/emginsight/fatigue/README.md) (Chinese)

**Data quality.** All 156 trials contribute valid windows. Reading all trials with four channels, 50 trials need a repair at their end: 54 zero-padded EMG tail rows and 8 rating rows with irregular times are removed in total, in memory only. The three levels have 7,687, 7,966 and 7,357 valid windows. Ratings never decrease within any trial of this dataset, so the fatigue experiment also compares against "elapsed exercise time only". [Quality record per trial](../results/fatigue/full_dataset/records.csv) · [All-trial metrics and support](../results/fatigue/full_dataset/metrics.json)

## From raw recordings to the sample counts in the report

**A row is one sampling moment, a window is consecutive rows from one recording, and one person can contribute several recordings.** All three main experiments group by person, so all of a person's recordings stay in the same group. The table gives the **filtered window counts** of the fixed training, validation and test split. Neighbouring windows overlap, so generalisation to new users must also be judged by the number of people.

| Main experiment | Training: people / windows | Validation: people / windows | Test: people / windows | Material you can check without the raw data |
| --- | ---: | ---: | ---: | --- |
| C six gestures | 22 / 7,769 | 7 / 2,860 | 7 / 2,457 | [Gesture, prediction and record name per window](../results/gesture/classification/test_predictions.csv) |
| D ten continuous force channels | 26 / 175,652 | 9 / 59,709 | 9 / 63,215 | [Error of each force sensor](../results/force/regression/per_target.csv) |
| E three self-reported fatigue levels | 8 / 13,732 | 3 / 6,738 | 2 / 2,540 | [Ratings and predictions per window for the fixed test users](../results/fatigue/full_dataset/test_predictions.csv) |

The fatigue report also gives a four-fold person-level evaluation covering all 13 people, in which each person is an outer test user in exactly one fold; its 23,010 pooled windows come from the same 156 trials. [Four-fold results per window](../results/fatigue/full_dataset/grouped_predictions.csv)

## Preparing the data to reproduce the experiments

All paths are relative to the repository root. Keep the original user folders and file names when unpacking; the CSV result tables and the figure on this page can be read without the raw data.

| Data source | Folder | What the main experiments need |
| --- | --- | --- |
| [UCI gestures](https://archive.ics.uci.edu/dataset/481/emg+data) | `data/raw/EMG_data_for_gestures-master/` | Directly contains `01/` to `36/` and their TXT files; avoid an extra nested folder of the same name when unpacking |
| [putEMG authors' downloader](https://github.com/biolab-put/putemg-downloader) · [university cloud drive](https://chmura.put.poznan.pl/s/45NY5snj0U4tgQz) | `data/raw/EMG_data_for_putemgforce/` | Choose `data-csv` of `emg_force` and keep the long-repetition trials in `emg_force_XX/`. The list and participant table at the top level are used to check records and audit the population |
| [Zenodo fatigue v2](https://zenodo.org/records/14182446) | `data/raw/EMG_data_for_ZenodoTired/` | Unpack both the EMG and the rating archives until `subject_1/` and the other user folders with their trial CSV files appear under both top-level folders; keep the protocol table for checking |
