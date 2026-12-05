# EMG-Insight: Gesture Recognition, Finger-Force Estimation and Fatigue Classification from Surface EMG for New Users, with a Two-Channel Prototype

61.501 Production Ready ML · 2026 · Group 12 · Final Report

Members: Ma Mingyang · Han Yuchen · Zhou Ying · Wei Xin · Gao Ruiyan · Li Ji　·　[Code repository](https://github.com/miemiess/EMG-Insight) · [Interactive demo](https://miemiess.github.io/EMG-Insight/) · Contributions in Appendix B

## 1　Executive Summary

When someone puts on a muscle sensor for the first time, can a system trained only on other people tell which movement they make, how much force they use, or whether they feel tired? We answer these three questions along three training directions, **gesture classification**, **finger-force regression** and **fatigue classification**, each on its own public dataset. All three follow the same protocol: participants are split into training, validation and test groups first; models and hyperparameters are selected on the validation group only; the selected model is evaluated once on test participants it has never seen and compared with simple baselines. Every model is classical machine learning; no deep learning is used. To test whether the methods carry beyond public data, we also built a two-channel EMG recorder (ESP32-S3 + ADS1292R) and tested four gestures on one team member.

| Direction | Training and selection | Selected model on new users | What it means for a user |
| --- | --- | --- | --- |
| Gesture classification (6 classes) | 12 candidates, selected on 7 validation users | 7 held-out users: random forest macro-F1 0.773, accuracy 77.61%; majority class 0.049 | With rejection, accepted windows are 93.59% correct, but only 59.0% of known windows are accepted |
| Finger-force regression (10 outputs) | 72 candidates, 9 validation users | 9 held-out users: rest calibration + random forest + 5-window smoothing, mean RMSE 73.21; mean baseline 83.46; 9/9 users beat the baseline | Follows the rise and fall of force; peak amplitude is still underestimated |
| Fatigue classification (3 levels) | 9 candidates; 4 person-level folds, with selection repeated inside each fold | 13 people: four-muscle EMG macro-F1 0.496; majority class 0.215; elapsed time only 0.526 | Under this protocol, a clock still predicts self-reported fatigue better than EMG |
| Application: two-channel device | Leave-one-round-out LDA; cross-user estimate from 35 UCI people at the same two positions | One team member 85.8%; new UCI users without calibration 78.4%, after a 12 s calibration 89.8%–90.6% | Two electrodes can demonstrate four gestures live, but each new user should calibrate first |

We recommend using the gesture model for reversible, offline interaction demos together with rejection, and the force model for trend replay with rest calibration; the fatigue feature should not be deployed until it beats the elapsed-time baseline. All three directions reach the same conclusion: **the gap between models is far smaller than the gap between people**. Recording more, different people and calibrating per person is more effective than further tuning.

## 2　Background, Problem and Objectives

Surface electromyography (sEMG) records the electrical activity of muscles. In assistive interaction, gestures express what the user intends, finger force says how strongly, and fatigue limits whether the user can keep going. The three errors have different costs: one misread gesture triggers a wrong command, underestimated grip force hides force peaks, and declaring fatigue too early interrupts rehabilitation exercise. The tasks serve prosthetic and assistive control, home rehabilitation monitoring and strain prevention, which is how this project addresses the **AI for Social Good** theme. The difficulty is that electrode position, skin, fat and anatomy differ from person to person, so a model that works on its training group can fail on the next person. Every result is therefore scored only on people the model has not seen. [Project proposal](Group_12_EMGInsight_Visual_Proposal_Revised.pdf)

### 2.1　Related Work

Hudgins et al. (1993) established the window → time-domain features → classifier paradigm for myoelectric control; Englehart and Hudgins (2003) used RMS, waveform length and similar features with linear discriminant analysis (LDA) for real-time control on windows of about 200 ms. We keep this lightweight design and focus on which movements remain separable the first time a user is seen, and how much coverage rejection costs. Kaczmarek et al. (2019) compared electrode layouts and features on putEMG; on the related putEMG-Force we change the target to the synchronised force-sensor readings. Cerqueira et al. (2024) published EMG with self-perceived fatigue ratings; we add a model whose only input is elapsed exercise time, to test whether EMG adds information. Surface EMG can be approximated as zero-mean Gaussian noise whose amplitude follows muscle activation (Hogan and Mann, 1980); Section 7.4 uses this to generate simulated users. [Gesture reference implementation](https://github.com/Akshar51k/emg_hand_gesture_classifier/tree/7383e1d3cae8960b9089c85b23f77c7da7aebce6)

### 2.2　Objectives and Outcome

| ID | Objective | Success criterion | Outcome |
| --- | --- | --- | --- |
| O1 | Recognise six gestures on unseen users | Beat the majority-class baseline; report per-class and per-user results | Met: macro-F1 0.773 (Section 4) |
| O2 | Estimate finger force on unseen users | Every test user beats the mean baseline | Met: 9/9 users (Section 5) |
| O3 | Classify self-reported fatigue on unseen users | Beat both the majority-class and the elapsed-time baselines | Partly met: beats the majority class only (Section 6) |
| O4 | Study the effect of channel count and number of training people | Quantify how performance changes with each | Met: Sections 4.2 and 5.2 |
| O5 | Deliver a reproducible, deployable pipeline | One command per experiment; packaged inference; automated tests | Met: 172 tests, FastAPI online service, 5 Docker images, GitHub Actions CI and Kubernetes deployment, web demo |
| O6 | Test gestures on our own two-channel device | Stable recording; four gestures above the majority class; calibration needed for a new user | Partly met: one person measured at 85.8%; cross-user conclusions come from UCI and simulation (Section 7) |

## 3　Data and Shared Training Framework

### 3.1　Data and Exploration

| Direction | Data | Labels, split and key quality checks |
| --- | --- | --- |
| Gesture | UCI EMG Data for Gestures, 36 people, 8 forearm channels | 22/7/7 people for training, validation and test. Label 0 is unlabelled and class 7 has complete windows only in the training group, so the main task uses classes 1–6; one record of user 34 has a missing column in its last line and is skipped |
| Force | putEMG-Force, 44 people, 24 channels; 85 `repeats_long` records | 26/9/9 people; different days of one person stay in the same group. The ten `FORCE_*` columns are measured readings; the command is zero for the first four seconds, which are used for calibration |
| Fatigue | Zenodo v2, 13 people × 12 trials = 156 trials; four same-side muscles per trial, eight muscles over both arms | Self-reported level 0/1/2. 1259 Hz EMG is paired with 50 Hz ratings by person and trial. Fixed split of 8/3/2 people, plus four person-level folds |
| Device | Our ESP32-S3 + ADS1292R, 2 forearm channels, 2000 Hz; one team member, 5 rounds × 4 gestures | The desktop app labels each gesture at its cue time; leave-one-round-out evaluation; plus 35 UCI people at the same two positions and 5 simulated users marked `synthetic` |

Three data checks changed the modelling directly. Class 7 in UCI does not allow a cross-user recall estimate, so the task is fixed at six classes. putEMG-Force sensors can drift from zero after exertion, so the target is defined as the change in force relative to rest. All 156 Zenodo rating sequences never decrease, so an elapsed-time baseline is mandatory and a monotone output is worth considering. "0" means different things in two datasets: unlabelled UCI windows are used to study rejection, while level 0 in Zenodo is a genuine "not tired" sample. [Data preparation and fixes](datasets.md)

![One raw signal from each public dataset with its label at the same time](images/dataset-signals.png)

*Figure 1　Raw signals and labels from the three public datasets. Gestures alternate with unlabelled stretches; measured force does not coincide with the command trajectory and starts below zero; self-reported fatigue only rises over time. Recreate with `python docs/make_dataset_figure.py`.*

### 3.2　End-to-End Pipeline

```mermaid
flowchart TD
    A[Public raw records and labels] --> B[Check participants, channels, records and time axes]
    B --> C[Group by participant first, then window inside each record]
    C --> D[Filtering, features and labels per direction]
    D --> E[Fit scaling and candidate models on training people]
    E --> F[Compare candidates on validation people: model, hyperparameters, threshold]
    F --> G[Evaluate once on held-out people or outer folds, against baselines]
    F --> H[Save model, feature order, preprocessing settings and model card]
    I[Raw file from a new user] --> J[Same preprocessing and feature extraction]
    H --> K[Batch inference]
    J --> K
    K --> L[Per-window results, summary, drift alerts and case replay]
```

*Figure 2　Data flow for training and inference. In the four fatigue folds, inner selection and outer evaluation run separately in each fold. Rendered from the Mermaid source in this section.*

### 3.3　Shared Training Protocol

All three directions use the same protocol; the "training process" subsection of each chapter only describes differences.

1. **Split by person.** With fixed seed 42, participants are divided into training, validation and test groups before windowing, so overlapping windows or recordings from different days of one person never appear on both sides.
2. **Features.** For each channel and window we compute RMS (root mean square, energy), MAV (mean absolute value, amplitude) and WL (waveform length, the sum of absolute differences between neighbouring samples, a measure of complexity); fatigue adds mean and median frequency. Scaling means and variances are estimated on training people only.
3. **Candidates and selection.** Each direction lists a grid of models, hyperparameters and feature sets. Every candidate is fitted on training people and ranked on validation people by a metric fixed in advance: macro-F1 (the unweighted mean of per-class F1) for classification and the mean RMSE over ten outputs for regression. The selected model is not refitted on validation data; it is evaluated once on the test people.
4. **Baselines and metrics.** Classification reports accuracy and per-class precision, recall and F1 against the majority class; regression reports MAE, RMSE and R² against the training mean; fatigue also has a kNN baseline that uses only elapsed exercise seconds.
5. **Why there are no loss curves.** Random forest, logistic regression, kNN, ridge regression and LDA are not trained over epochs, so there is no per-epoch loss. The training process is shown in three other ways: the comparison of all candidates on validation, curves for choosing hyperparameters such as a threshold or smoothing width, and learning curves that change only the number of training people.

The implementation uses NumPy, SciPy, pandas, scikit-learn and Matplotlib. Our shared layer implements windowing, features, scaling, kNN, logistic regression, ridge regression and constant baselines; tree models come from scikit-learn. Single-window features can be checked with `from emginsight.features import extract_time_features`. Each direction trains, selects, tests and draws its figures with one command, listed in Appendix A. The experiment reports under `results/` are generated by these commands and written in Chinese; every number needed is repeated in this report. [Code overview](https://github.com/miemiess/EMG-Insight/blob/main/src/emginsight/README.md) · [Feature implementation](../src/emginsight/features/time_domain.py)

## 4　Direction 1: Gesture Recognition

### 4.1　Task and Data

Within one eight-channel window from a new user, distinguish rest, fist, wrist flexion, wrist extension, radial deviation and ulnar deviation. Windows are 200 samples long with a step of 100 and never cross a gap longer than 20 ms; only windows with a single clean label are used, giving 7,769, 2,860 and 2,457 windows for training, validation and test.

### 4.2　Training Process

**Candidates and selection.** Two feature sets (RMS and MAV per channel, 16 features, or adding WL for 24) and three models with two hyperparameter settings each give 12 candidates: logistic regression with L2 weight 0.001/0.01, kNN with 5/15 neighbours, and random forests with 20/100 trees. Figure 3a shows their macro-F1 on 7 validation users: all lie between 0.785 and 0.822, and the random forest with 24 features and 100 trees is selected (0.8219). WL adds only 0.0018 for the forest and lowers kNN, so on this data neither the model nor the feature set is the bottleneck. During development we first compared only logistic regression and kNN (test 0.761); adding the random forest raised it to 0.773. [Candidate settings and validation scores](../results/gesture/classification/validation.csv)

**Rejection threshold.** A wrong command is worse than no command, so the model outputs "unknown" when the highest class probability falls below a threshold. The threshold is also chosen on validation users only: scanning 0–0.95 by seven-class macro-F1 (six gestures plus unlabelled "unknown") selects 0.75 (Figure 3b).

**How many channels are needed.** With the forest and features fixed, we add on validation users, one at a time, the channel that raises macro-F1 most (greedy forward selection, by Han Yuchen). Four channels keep most of the information and two drop clearly, which is the problem the device in Section 7 faces. The original test users had been used in earlier experiments, so this table is an exploratory comparison. [Ablation report](../results/gesture/channel_ablation/report.md)

| Channels | IDs | Validation macro-F1 | Test macro-F1 | Loss against eight channels in the same run |
| ---: | --- | ---: | ---: | ---: |
| 1 | 8 | 0.4361 | 0.4458 | 0.3245 |
| 2 | 5, 8 | 0.5778 | 0.5473 | 0.2230 |
| 4 | 2, 4, 5, 8 | 0.7581 | 0.7129 | 0.0574 |
| 8 | all | 0.8221 | 0.7703 | 0 |

**Learning curve.** With the selected configuration fixed, only the number of training people changes, with 5 random draws of training people at each size. Median macro-F1 rises from 0.563 with 1 person to 0.793 with 4 and 0.822 with 22 (Figure 3c): adding training people helps an order of magnitude more than changing the model. [Learning-curve results](../results/learning_curve/report.md)

![Gesture training process: candidate comparison, rejection threshold and learning curve](figures/train_gesture.png)

*Figure 3　Gesture training process (all on validation users). (a) Macro-F1 of the 12 candidates, the red arrow marks the selected model; (b) rejection-threshold scan, the dotted line is the selected 0.75; (c) learning curve, dots are individual draws, the line is the median, the dashed line is the majority-class baseline. Recreate with `make_training_figures.py` (Appendix A).*

### 4.3　Test Results and Failure Cases

On the 7 held-out users, accuracy is 77.61% and macro-F1 0.7728; always predicting the training majority class "rest" gives only 17.09% and 0.0487. All 420 rest windows are correct; errors concentrate on movements that share forearm muscles: 89 of 415 radial-deviation windows are classified as wrist extension, giving radial deviation a precision of 0.787 but a recall of only 0.571. Mapped to directional control, the model would notice that the user is moving but could choose the wrong direction. Per person, accuracy ranges from 62.82% to 99.07%; the average hides the difficulty some users have. [Per-class results](../results/gesture/classification/per_class.csv)

![Confusion counts of the six gestures on the seven held-out users](../results/gesture/classification/confusion.png)

*Figure 4　Rows are true gestures and columns are predictions (1 rest, 2 fist, 3 wrist flexion, 4 wrist extension, 5 radial deviation, 6 ulnar deviation); the radial-deviation row and the wrist-extension column locate the error above. Recreate with command C in Appendix A.*

With the 0.75 threshold, only 59.0% of known test gestures are accepted, but accuracy on the accepted windows rises to 93.59%; 33.8% of 5,565 unlabelled windows are rejected and seven-class macro-F1 rises from 0.336 to 0.402. Unlabelled stretches may contain genuine rest, so coverage of unknown movements is limited. [Full experiment and threshold comparison](../results/gesture/classification/report.md)

### 4.4　Summary

Six gestures can be recognised on new users (0.773 against 0.049), and the conclusion is stable: the 12 candidates differ by only about 0.04, while people differ by tens of percentage points. Usability depends on rejection and on the number of electrodes: rejection trades coverage for 93.6% reliability; four channels are the cost-saving configuration worth validating first, while two channels need the calibration strategy of Section 7.

## 5　Direction 2: Finger-Force Estimation

### 5.1　Task, Target and Calibration

From 24 EMG channels, estimate the readings of 10 force sensors at once, a multi-output regression. Each record is first band-passed causally at 20–500 Hz and cut into 1024-sample windows with a 512-sample step (nominal 5120 Hz, about 200 ms). The command is zero for the first four seconds of every record: the median measured force in this stretch defines each sensor's zero, and the EMG features of the same stretch serve as the person's own rest reference; calibration windows are excluded from training and scoring. The target is the mean force in a window relative to that zero. [Data and target definition](../results/force/regression/report.md)

### 5.2　Training Process

**Starting point.** The first version used only 3 people without calibration; test R² was −0.498, worse than the mean baseline (−0.485), while R² inside a single record reached 0.51. The problem was the difference between people, not model capacity. We therefore expanded to 44 people and made per-person normalisation one of the candidate dimensions.

**Candidates and selection.** 72 candidates = 3 amplitude scales (raw, log, log minus own rest) × 2 feature sets (RMS+MAV, or adding WL) × 4 models (ridge regression with α = 1/10/100, or a random forest of 100 trees with at least 10 samples per leaf and 30% of samples per tree) × 3 causal smoothing widths (none, mean of the last 3 or 5 windows). Figure 5a shows that the scale matters most: for the unsmoothed random forest, validation RMSE drops from 79.37 on the log scale to 73.86 after subtracting rest; 5-window smoothing lowers it further to 71.73, at the cost of slower response to quick changes. The selected candidate is "log minus rest + 24 features + random forest + 5-window smoothing". [Validation selection table](../results/force/regression/validation.csv)

**Learning curve.** As training grows from 1 to 26 people, median validation RMSE falls from 84.12 to 71.73 and is still falling at 26 (Figure 5b).

![Force training process: 72 candidates and learning curve](figures/train_force.png)

*Figure 5　Force training process (9 validation users). (a) Each line is one scale and model, taking the better of the two feature sets; solid lines are random forests, dashed lines the best ridge α; (b) learning curve, the dashed line is the training-mean baseline. Recreate with `make_training_figures.py` (Appendix A).*

### 5.3　Test Results and Failure Cases

| 9 test users, 63,215 windows | Mean MAE | Mean RMSE | Mean R² |
| --- | ---: | ---: | ---: |
| Training-mean baseline | 62.37 | 83.46 | −0.006 |
| Rest calibration, random forest, 5-window smoothing | **53.42** | **73.21** | **0.238** |

All nine users have a lower RMSE than their baseline, but two still have negative R² (Figure 6a). Sensors also differ: FORCE_7–10 reach R² of 0.36–0.47, FORCE_1 only 0.032. User 46 in Figure 6b is the median test user: the timing of rises and falls is followed, but peaks are clearly underestimated; when a sensor's zero drifts during exertion, a single calibration at the start cannot stay accurate. Errors are in the device's raw units. [Per-user metrics](../results/force/regression/per_user.csv) · [Per-target metrics](../results/force/regression/per_target.csv)

![Force-regression R² of the nine new users and the mean baseline](../results/force/regression/per_user_r2.png)

*Figure 6a　Users 16 and 17 have negative R²: the model still beats the training-mean baseline, but explaining an individual's force changes remains hard. Recreate with command D1 in Appendix A.*

![Measured force, model prediction and mean baseline for the ten sensors in one record of user 46](../results/force/regression/test_curves.png)

*Figure 6b　After about 220 s, the rises and falls of the fourth finger group and the multi-finger stage are easy to follow; comparing peak heights shows the amplitude error. Recreate with command D1 in Appendix A.*

### 5.4　Extensions: Force Levels and Day-to-Day Change

| Output and unit of evaluation | Training process and result | Baseline and main limitation |
| --- | --- | --- |
| Whole-hand rest, light, heavy; the same 63,215 windows | We first tried "regress, then convert to a level"; test macro-F1 was only 0.376 (regression shrinks toward the mean and misses "heavy"). We switched to a class-balanced random forest trained directly on levels. Labels first came from the strongest sensor, agreeing with the command 55.3% of the time; using the second-strongest sensor raised this to 75.3%. Final accuracy 59.46%, macro-F1 0.511 | Majority-class F1 0.230. Light-level recall only 0.202: 10,829 of 18,205 light windows are classified as rest |
| Change in hold-phase force from the baseline day to the repeat day; 9 people × 2 levels | The model of 5.2 is frozen; a ridge regression is fitted on the ten predictions of the same movement, using 6 people for fitting and 3 for selection, which selects α = 100. Test change MAE 27.76, direction correct 14/18 | Always predicting no change gives MAE 38.02; using FORCE_8 alone gives 27.05. The test users had been used during exploration |

[Force-level experiment](../results/force/levels/report.md) · [Day-to-day experiment](../results/force/change/report.md)

### 5.5　Summary

The most effective step for force was not a different model but **per-person normalisation**: 4 s of rest lowered validation RMSE by about 5.5 and let all 9 new users beat the baseline. The model is suited to telling whether and when someone exerts force, not to serving as a force gauge; at the coarse level, light force is still missed.

## 6　Direction 3: Fatigue Classification

### 6.1　Task and Baselines

Predict the self-reported level during a trial: not tired, transitioning, tired. Windows are about 4 s long with a 2 s step, and only stretches with one rating throughout are used, giving 23,010 windows. Because all 156 rating sequences never decrease, elapsed exercise seconds alone may already score well without any sensor. Both a kNN on elapsed seconds (k = 61) and the majority class therefore serve as baselines. [Time alignment and windowing rules](../src/emginsight/fatigue/README.md)

### 6.2　Training Process

**Iteration 1: single-channel pilot.** Using only the right biceps in trial 5, we compared amplitude and frequency features: macro-F1 on two test users was 0.391, below the time baseline at 0.416. We then moved to all 156 trials and the four same-side muscles of each trial. [Single-channel pilot](../results/fatigue/single_channel_biceps/report.md)

**Iteration 2: four muscles, each window alone.** The first version classified every window independently; macro-F1 over four person-level folds was only 0.388, and only 1 of 13 people beat the time baseline (Figure 7b).

**Iteration 3: temporal features and monotone output.** Fatigue builds up slowly, and single windows are noisy. The second version builds three versions of each muscle's 5 features (log RMS, MAV and WL, mean frequency, median frequency): the causal mean of the past 15 windows (about 30 s), the change from the person's baseline over the first 5 windows of the trial (about 10 s), and the 15-window trend, giving 5 × 3 × 4 = 60 inputs that all use only current and past data. Because the self-reports only rise, predictions take the cumulative maximum within each trial. Figures 7c and 7d use held-out participant 10 as an example: the median frequency of the posterior deltoid falls by about 18 Hz from the start, the typical shift of power toward low frequencies in fatigued muscle fibres; the logistic regression's three class probabilities move with it, the per-window class jumps back once, and the cumulative maximum corrects it. This design was chosen by comparison only on the 11 development users of the fixed split.

**Candidates and selection.** Three inputs (four same-side muscles, the prime mover alone, four muscles plus elapsed time) are each tried with three classifiers: class-balanced logistic regression, and extremely randomised trees (160 trees, at least 5 or 20 samples per leaf). On the fixed split, selection uses the mean per-person macro-F1 of 3 validation users (Figure 7a), which selects logistic regression for four muscles. In the four person-level folds, each fold again holds out 3 of its training people for inner selection, then refits on all of the fold's training people; every participant enters the outer test exactly once. [Four-muscle features and model card](../results/fatigue/full_dataset/model_card.json)

![Fatigue training process: selection, iterations and one held-out trial](figures/train_fatigue.png)

*Figure 7　Fatigue training process. (a) The 9 candidates on the fixed split; (b) four-fold results of two versions of the four-muscle model and two baselines; (c) median frequency of held-out participant 10, trial 11, the orange band is the personal baseline; (d) class probabilities of the same trial, with the self-report, the per-window class and the cumulative maximum; the red box marks the corrected jump back. (a)(b) come from `results/fatigue/`; (c)(d) are recomputed from raw data and the saved model by `present_fatigue.py` in Appendix A.*

### 6.3　Test Results and Failure Cases

| Method | Fixed test, 2 people, macro-F1 | 4 folds pooled, 13 people, macro-F1 | 4 folds, mean per-person F1 |
| --- | ---: | ---: | ---: |
| Majority class | 0.115 | 0.215 | 0.137 |
| Elapsed time only | 0.442 | **0.526** | **0.517** |
| Prime mover only | 0.554 | 0.456 | 0.439 |
| Four-muscle EMG | 0.485 | 0.496 | 0.483 |
| Four-muscle EMG + time | 0.540 | 0.489 | 0.485 |

The four-muscle model rose from 0.388 in the first version to 0.496, but stays below elapsed time alone at 0.526 and beats the time baseline for only 4 of 13 people (Figure 8). The ranking on the two fixed test people differs from the four folds, which shows that two new users alone would overstate the advantage of one input.

| Self-reported level | Windows in 4 folds | Precision | Recall | F1 |
| --- | ---: | ---: | ---: | ---: |
| 0　Not tired | 7,687 | 0.629 | 0.577 | 0.602 |
| 1　Transitioning | 7,966 | 0.373 | 0.224 | 0.280 |
| 2　Tired | 7,357 | 0.503 | 0.764 | 0.607 |

The transition level has the most windows but the lowest recall: 4,111 of 7,966 transition windows are classified as tired, so a prompt to stop exercising based on the model would interrupt users too early. The monotone constraint keeps an early upgrade until the end of the trial. [Full results](../results/fatigue/full_dataset/report.md) · [Per-class metrics](../results/fatigue/full_dataset/metrics.json)

![Four-muscle EMG against the elapsed-time baseline for 13 participants](../results/fatigue/full_dataset/per_subject.png)

*Figure 8　Macro-F1 computed per person shows the gains and losses behind the average. Recreate with command E2 in Appendix A.*

### 6.4　Summary

Temporal features, a personal baseline and monotone output improved the EMG model by 0.11 macro-F1, and the drop in median frequency agrees with fatigue physiology; but under this sustained-exercise protocol, elapsed time itself is the stronger predictor. This is an honestly reported negative result: without the time baseline, 0.496 would look like success. Testing whether EMG carries information beyond time needs a protocol with rest and recovery.

## 7　Application: Our Two-Channel Device

The public gesture data use an 8-channel armband, while a low-cost device can often place only two electrodes and must cope with dry electrodes and being put on again each time. We built a two-channel recorder to answer three questions: where the two electrodes should go, whether measured signals separate rest, fist, wrist flexion and wrist extension, and how much calibration a new user needs.

### 7.1　Device and Guided Recording

The device combines an ESP32-S3 with the ADS1292R two-channel 24-bit biopotential front end, sampling at 2000 Hz with right-leg drive and lead-off detection. The firmware runs sampling and USB transmission on separate cores, and every frame carries a sequence number and a CRC. The desktop app's guided mode walks through electrode placement, a signal check and cue-tone recording of 5 rounds × 4 gestures (2 s prepare, 3 s hold, 3 s relax); labels are written at the cue times, and leave-one-round-out accuracy is shown at the end. S01's 162 s recording contains 324,841 samples, with only 2 lost and 0 CRC errors. [Device project](../hardware/README.md) · [Desktop app](../hardware/tools/viewer/README.md)

![Recording setup and frames from the demo video](images/device_scenes.jpg)

*Figure 9　(a) Recording setup: a strap holds the two electrode boards on the forearm, with the development board on the right; (b)(c) frames from the demo video: both channels burst during wrist extension and fist. The app's result page is in Appendix Figure C1.*

### 7.2　Training Process

**Electrode positions chosen from data.** On UCI, each person is aligned anatomically (the electrode most active in wrist flexion is 0°, neighbouring electrodes are 45° apart), and all 28 two-electrode pairs are tried: LDA is trained on one record of a person, tested on another and then swapped. The best pair is 0° (palmar flexors) plus 135° (dorsal extensors) at 89.8% on average; the worst is 77.2% (Appendix Figure C3). The two electrodes are therefore placed at 0° and 135°. [Placement guide (Chinese)](../hardware/docs/贴放指引-前臂双通道手势.md)

**Model.** After trimming 0.5 s from both ends of each hold, 200 ms windows with a 50 ms step give 734 windows; each channel contributes log RMS, MAV and WL for 6 features, which are scaled and passed to LDA: one mean per class and one covariance shared by all classes, giving straight decision boundaries and fitting in milliseconds, which suits on-site calibration. Evaluation leaves one round out: train on 4 rounds, test on the 5th, rotating 5 times. On the same person, a random forest reaches 86.9%, SVM 83.7%, kNN 82.0% and logistic regression 78.9%, so more complex models bring no clear advantage; log RMS alone gives 69.9%, so MAV and WL are essential (Appendix C).

### 7.3　Measured Result: One Team Member, Dry Electrodes

Leave-one-round-out accuracy is **85.8%**, macro-F1 0.852, 78.2%–94.6% across rounds; recall is 100% for rest and 98.4% for extension, 85.8% for fist and only 59.2% for flexion. The reason is visible in the signals (Figure 10): the dorsal CH2 sits at 3.3 µV at rest and rises to 90–195 µV during gestures, while the palmar CH1 already shows 58.7 µV at rest (18 times higher) mixed with ECG spikes at about 76 per minute, the typical picture of high and unbalanced dry-electrode impedance (Drake and Callaghan, 2006). Using CH2 alone even gives 86.9%; CH1 alone gives 62.5%. **The bottleneck is the electrode, not the model.**

![S01 measured signals](../results/hardware/s01_signals.png)

*Figure 10　(a) Both channels and gestures over the whole recording, red ticks are bad frames; (b) round 3 enlarged; (c) RMS per gesture (log axis); (d) ECG spikes on CH1 while relaxing; (e) noise spectrum at rest. Recreate with command G in Appendix A.*

### 7.4　How Much Calibration Does a New User Need?

With only one measured person, we estimate the effect of changing user with 35 real UCI participants at the same two positions and 5 simulated users (SIM01–SIM05) generated from S01: one measured user plus 5 simulated users form a 6-person cohort. The simulated users are **not measured participants**; they only test the cross-user workflow, their data are marked `synthetic`, and Appendix C describes how they are generated. "Calibration" means that the new user first records 1 round (3 s per gesture, about 12 s).

| Strategy | UCI, 35 real people | 6-person cohort (S01 + 5 simulated) | S01 as the new user |
| --- | ---: | ---: | ---: |
| A　Others' model used as is, no calibration | 78.4% | 52.3% | 45.5% |
| B　As A, features minus own rest mean | 73.2% | 48.8% | 48.9% |
| C　Others' data and own 1 round, equal weight | 86.1% | 70.6% | 72.4% |
| D　Own 1 round only | 89.8% | **90.5%** | 83.7% |
| E　Shared covariance from everyone, class means from own 1 round | **90.6%** | 85.3% | 79.1% |
| F　Own 4 rounds, leave one round out in the same session | — | 93.8% | 85.8% |

This is a domain-shift problem: other people's model used directly on a new user averages 78.4%, with the worst tenth below 57.3%; after about 12 s of own calibration it rises to 89.8%. E re-estimates only the class means and keeps everyone's covariance, averaging 90.6% and lifting the worst user from 53.3% to 58.0%. Subtracting the rest level (B) makes things worse. The 6-person cohort shows the same trend, more pessimistically: S01 recognised by a model of the other 5 simulated users reaches only 45.5%, and 83.7% after one round of own calibration; with each person trained on their own 4 rounds, S01 reaches 85.8% and the 5 simulated users 81.9%–100% (Figure 11b). **Before a two-channel device is handed to a new user, they should record one calibration round.**

![Across users: real UCI data and simulated users](../results/hardware/cohort.png)

*Figure 11　(a) The same round from S01 and simulated user SIM03; (b) each person's own model, dark is measured, hatched is simulated; (c) the six strategies; (d) sensitivity to between-person differences, stars are the real UCI values. Recreate with command G in Appendix A.*

## 8　Cross-Direction Discussion and Bias Audit

### 8.1　What the Three Directions Taught Us

| Finding | Gesture | Force | Fatigue | Device |
| --- | --- | --- | --- | --- |
| Models differ little, people differ a lot | 12 candidates within 0.04; per-person accuracy 63%–99% | 2 of 9 people still have negative R² | Per-person F1 0.37–0.60 | 5 models within 8 points; dorsal-only and palmar-only differ by 24 |
| More people beat more tuning | 1 → 22 people: F1 0.56 → 0.82 | 1 → 26 people: RMSE 84.1 → 71.7, still falling | — | Own calibration saturates after 1 → 2 rounds |
| Per-person normalisation or calibration is the cheapest gain | — | 4 s of rest: RMSE −5.5 | Temporal features and a baseline from the first 10 s of the trial: F1 +0.11 | 12 s of gestures: 78.4% → 89.8% |
| The baseline decides the conclusion | Majority class 0.049 | Training mean 83.46 | Elapsed time 0.526 beats EMG | No calibration 78.4% |

These comparisons measure the effect of changing a whole feature group or pipeline step; the physiological importance of individual muscles would need single-factor ablations. [Gesture candidates](../results/gesture/classification/validation.csv) · [Force candidates](../results/force/regression/validation.csv) · [Fatigue comparison](../results/fatigue/full_dataset/report.md)

### 8.2　Differences Between Users and Bias Audit

| What we audit | Difference seen in held-out results | Interpretation |
| --- | --- | --- |
| Gesture: weighting of users | Accuracy averaged per user 77.75%, per window 77.61%; individual range 62.82%–99.07% | The averages agree but hide large individual drops; pure gesture holds do not represent transitions in continuous use |
| Force: participant make-up | All 9 are right-handed, aged 19–37. The 2 F participants average RMSE 64.41 (baseline 70.22), the 7 M participants 74.14 (baseline 84.95) | Both groups beat their own baseline; with denominators of 2 and 7, no sex difference or population fairness can be inferred. Left-handed users and other ages are not validated |
| Fatigue: trial length and individuals | 1,096–2,676 windows per person; four-muscle mean per-person F1 0.483, time baseline 0.517 | Pooling all windows gives long trials more weight, so per-person results are reported as well |
| Device: measured and simulated | Only 1 team member measured in one session; simulated between-person differences come from 35 UCI people | The measured result represents one person in one session; simulation carries no demographic information and is not used for fairness judgements |

[Gesture predictions per window](../results/gesture/classification/test_predictions.csv) · [Force errors per user](../results/force/regression/per_user.csv) · [Fatigue scores per user](../results/fatigue/full_dataset/per_subject.csv)

## 9　Recommendations, Deployment and Monitoring

1. **Calibrate before use.** For force, 4 s of rest each time; for two-channel gestures, about 12 s of gestures for each new user. For gestures, "subtracting the rest level" made results worse; recording real gestures is what helps.
2. **Prioritise recording more participants.** Learning curves in two directions show that more people help more than tuning; force is still improving at 26 people.
3. **Pair the gesture interface with rejection.** Four channels (2, 4, 5, 8) are a possible cost-saving configuration, to be confirmed on new users.
4. **Use force only as a coarse indicator.** Suited to whether and when someone presses, not to measuring force.
5. **Do not deploy the fatigue feature yet.** It must first beat the elapsed-time baseline on new users.
6. **Fix the electrodes of our device first.** Gel electrodes or conductive paste, skin preparation and secured leads; signal quality is a larger bottleneck than the model.

**Deployment.** Each direction has a Docker batch-inference image: put raw files in the input folder, run the Compose command of Appendix A, and receive per-window predictions, class probabilities, a summary and figures. When loading a model, the SHA-256 and library versions in the model card are checked and a mismatch is refused. In the force container, features plus inference take about 0.5 ms per window, and reading a CSV of about 400 MB including container start-up takes about 12 s. The device offers a second path: the desktop app's guided mode completes placement checks, calibration recording and evaluation in about 3 minutes. The web lab replays real test users and shows the training and development process.

**Online service and continuous deployment.** The gesture and fatigue models are also wrapped as a FastAPI service: `/gesture/predict` accepts eight-channel raw signals or a UCI file, `/fatigue/predict-file` accepts a four-muscle trial CSV, and both return the class and probabilities per window; `/health` serves container and Kubernetes probes, `/models` summarises the model cards, `/metrics` records request counts, time per window and the share of "unknown" and low-confidence windows, and `/docs` allows interactive use. At start-up the service also checks the SHA-256 and library versions, and inputs with an invalid shape or values return 422. Checked with a recording (rest → fist) of test user 09, who never took part in training, all 31 labelled windows are recognised correctly at about 0.2 ms per window. On every push, GitHub Actions runs all tests, builds the API image and smoke-tests it in a container, then deploys the image to a temporary kind Kubernetes cluster (2 replicas, readiness and liveness probes, CPU autoscaling) and tests it again through the Service; images from `main` are published to GitHub Container Registry. With cluster credentials configured in the repository, the same manifests deploy to a managed cluster such as EKS; this project runs no long-lived public cloud instance.

[Batch deployment](../deploy/README.md) · [Online service and CI/CD](../deploy/api/README.md) · [Kubernetes manifests](../deploy/k8s/) · [Workflow](../.github/workflows/ci-cd.yml) · [Interactive demo](https://miemiess.github.io/EMG-Insight/)

**Monitoring.** As a continuous service, record per user and device: time per window; input drift (the force container compares the log RMS of each channel in the rest stretch with 50 training records and raises an alert when at least six channels deviate by more than three standard deviations); a rising share of gesture "unknown" outputs (the user is far from the training distribution); and, on the device, lead-off, bad-frame share, packet loss and the rest RMS of both channels. Per-class recall should be checked regularly with labelled replays. [Monitoring fields](../deploy/force/README.md)

## 10　Limitations, Further Validation and Conclusion

**Limitations.** Few test people (gesture 7, force 9, fatigue 13), all healthy adults; all evaluation is offline; fatigue ratings are monotone within every trial, so the model cannot represent recovery after rest; the 11 development users used to design the fatigue features also enter the four-fold evaluation; some gesture and force iterations reused the same test users; the device was measured on one person in one session.

| Next study | Validation design | Results worth reporting |
| --- | --- | --- |
| Can gestures work with four channels in real use? | Independent new users perform continuous commands with natural transitions; four- and eight-channel configurations and the rejection threshold fixed in advance; electrodes re-applied on different days | False triggers per minute, known-gesture coverage and gesture recall |
| Can force track change within a person? | A synchronised independent force gauge, repeated calibration and retesting on different days | Per-person amplitude bias, change MAE, direction accuracy and missed light force |
| Can fatigue be predicted across protocols? | Alternate exercise and rest and vary task duration; keep the time baseline; compare predictions that allow recovery with monotone ones | Per-person F1 difference, transition recall, errors during recovery |
| Can the two-channel device be handed to new users? | At least 10 new participants, gel electrodes, re-applied twice on different days; compare direct use, own 1-round calibration and shared covariance | Per-person accuracy and its 10th percentile, calibration time needed, lead-off and bad-frame share |

**Further directions.** Fast adaptation to new users without deep learning: shared covariance plus own means needs only 12 s of data, and could be compared with CORAL feature alignment and sample re-weighting; mapping multi-channel covariance matrices to the tangent space may be more robust to electrode shift; fatigue could be combined with heart rate and motion data, and reformulated as ordinal regression or a "when will fatigue set in" time-to-event problem.

**Conclusion.** Of the three training directions, the clearest evidence is for recognising six predefined gestures on new users; the force model lowered the error for all nine new users, but amplitude accuracy limits fine control; for self-reported fatigue, the clock is still the strongest comparison. Our two-channel device reached 85.8% on one team member, and both real UCI data and simulation show that recording about 12 s of calibration before use is a precondition for a two-channel device. The lesson across all directions: on new users, **the people in the data matter more than the choice of model**, and splitting by person, selecting only on validation and comparing against the right baseline are what make a conclusion trustworthy.

## References

1. Hudgins B, Parker P, Scott RN. *A new strategy for multifunction myoelectric control*. IEEE Transactions on Biomedical Engineering, 1993, 40(1): 82–94. [PubMed](https://pubmed.ncbi.nlm.nih.gov/8468080/)
2. Kaczmarek P, Mańkowski T, Tomczyński J. *putEMG—A Surface Electromyography Hand Gesture Recognition Dataset*. Sensors, 2019. [Article](https://pmc.ncbi.nlm.nih.gov/articles/PMC6720505/)
3. UCI Machine Learning Repository. *EMG Data for Gestures*. [Dataset page](https://archive.ics.uci.edu/dataset/481/emg+data)
4. Biomedical Engineering and Biocybernetics Team. *putEMG & putEMG-Force*. [Release note](https://biolab.put.poznan.pl/putemg-in-now-available/)
5. Cerqueira S, Vilas-Boas R, Figueiredo J, Santos C. *A Dataset of sEMG and Self-Perceived Fatigue Levels for Muscle Fatigue Analysis*, v2, 2024. [Dataset and protocol](https://zenodo.org/records/14182446)
6. Englehart K, Hudgins B. *A robust, real-time control scheme for multifunction myoelectric control*. IEEE Transactions on Biomedical Engineering, 2003, 50(7): 848–854. [DOI](https://doi.org/10.1109/TBME.2003.813539)
7. Hogan N, Mann RW. *Myoelectric signal processing: optimal estimation applied to electromyography — Part I*. IEEE Transactions on Biomedical Engineering, 1980, BME-27(7): 382–395. [DOI](https://doi.org/10.1109/TBME.1980.326652)
8. Drake JDM, Callaghan JP. *Elimination of electrocardiogram contamination from electromyogram signals*. Journal of Electromyography and Kinesiology, 2006, 16(2): 175–187. [DOI](https://doi.org/10.1016/j.jelekin.2005.07.003)
9. Hermens HJ, Freriks B, Disselhorst-Klug C, Rau G. *Development of recommendations for SEMG sensors and sensor placement procedures*. Journal of Electromyography and Kinesiology, 2000, 10(5): 361–374. [DOI](https://doi.org/10.1016/S1050-6411%2800%2900027-4)
10. Texas Instruments. *ADS1291, ADS1292, ADS1292R: Low-power, 2-channel, 24-bit analog front-end for biopotential measurements* (SBAS502). [Product page and datasheet](https://www.ti.com/product/ADS1292R)
11. Phinyomark A, Phukpattaranont P, Limsakul C. *Feature reduction and selection for EMG signal classification*. Expert Systems with Applications, 2012, 39(8): 7420–7431.
12. Lobov S, Krilova N, Kastalskiy I, Kazantsev V, Makarov VA. *Latent factors limiting the performance of sEMG-interfaces*. Sensors, 2018, 18(4): 1122. (The original study behind the UCI gesture data.)
13. Cifrek M, Medved V, Tonković S, Ostojić S. *Surface EMG based muscle fatigue evaluation in biomechanics*. Clinical Biomechanics, 2009, 24(4): 327–340.
14. Pedregosa F, et al. *Scikit-learn: machine learning in Python*. Journal of Machine Learning Research, 2011, 12: 2825–2830.

## Appendix A　Reproducing Results and Figures from Raw Data

1. Run the commands below from the repository root. The reference environment is Windows, Python 3.12.14, CPU only; every direction uses a fixed participant split, with seed 42 for the main split. Pinned versions of NumPy, SciPy, pandas, scikit-learn, Matplotlib and the other libraries are in the deployment requirements. [Environment](../pyproject.toml) · [Pinned dependencies](../deploy/requirements.txt)
2. Unpack the raw data to the paths below, keeping participant and trial subfolders and label files. The full force experiment reads about 33 GB of CSV and builds a feature cache on its first run. Reports, validation tables and figures of each direction are written to `results/<direction>/`, models to `results/runs/`.

| Data source | Path under the repository root |
| --- | --- |
| [UCI EMG Data for Gestures](https://archive.ics.uci.edu/dataset/481/emg+data) | `data/raw/EMG_data_for_gestures-master/` |
| [putEMG-Force](https://biolab.put.poznan.pl/putemg-dataset/) | `data/raw/EMG_data_for_putemgforce/` |
| [Zenodo self-perceived fatigue v2](https://zenodo.org/records/14182446) | `data/raw/EMG_data_for_ZenodoTired/` |
| Our device recording (collected by the group; contains personal physiological signals and is not published for privacy reasons) | `data/raw/AD1292/S01/` |

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt -c deploy/requirements.txt
python -m pytest

# Direction 1, gesture (C): 12-candidate selection, rejection threshold, test, Figure 4; channel ablation
python -m emginsight.gesture.experiment
python -m emginsight.gesture.channel_ablation
# Direction 2, force (D1): 72-candidate selection, test, Figure 6; then levels (D2) and day-to-day change (D3)
python -m emginsight.force.regression
python -m emginsight.force.levels
python -m emginsight.force.change_experiment
# Direction 3, fatigue (E1 single-channel pilot; E2 all trials, selection, 4 person-level folds, Figure 8)
python -m emginsight.fatigue.single_channel
python -m emginsight.fatigue.full_dataset
# Learning curves (selected configuration fixed, only the number of training people changes)
python -m emginsight.learning_curve
# Figure 1 from the three raw datasets
python docs/make_dataset_figure.py
# Training-process Figures 3, 5, 7: for Figure 7(c)(d), first export one held-out trial from the Zenodo data and the fatigue model
python demo/web/export/present_fatigue.py
python docs/make_training_figures.py
# Device (G): electrode positions (Figure C3, needs UCI), simulated users, measured and cross-user experiments (Figures 10, 11, C2)
# The desktop app additionally needs python -m pip install -e ".[hardware]"
python hardware/tools/placement/uci_two_channel_placement.py
python hardware/tools/analysis/simulate_users.py
python hardware/tools/analysis/device_experiments.py
```

Device results are written to `results/hardware/` and simulated users to `data/interim/AD1292_simulated/`, all from fixed seeds. The firmware is built with ESP-IDF and the desktop app runs on PySide6. [Device README](../hardware/README.md) · [Device experiment report](../results/hardware/report.md)

**Versions and re-runs.** All code and results are on the main branch of the public repository; the submitted version is tagged `final`. We re-ran the project in two environments:

| Environment | System and main versions | What was verified |
| --- | --- | --- |
| Original experiments | Windows, Python 3.12.14, scikit-learn 1.7.2, pandas 2.3.3, NumPy 2.3.5, SciPy 1.18.1 | All experiments; two independent re-runs of the force metrics agree bit for bit |
| Reproduction check | macOS (Apple M2 Pro, 16 GB), Python 3.11.15, scikit-learn 1.7.2, NumPy 2.4.6 | All tests pass; the gesture experiment runs end to end from download to results |

On the two platforms, gesture macro-F1 of the 100-tree random forest is 0.7728 and 0.7703; logistic regression, kNN and the 20-tree forest agree bit for bit, so we attribute the difference to platform floating-point behaviour sending a few tree splits down different branches; the conclusions are unaffected. The force group statistics of §8.2 can be reproduced with:

```python
import pandas as pd

participants = pd.read_csv("data/raw/EMG_data_for_putemgforce/putEMG-participants.csv",
                           sep=";", encoding="cp1252")
errors = pd.read_csv("results/force/regression/per_user.csv")
audit = errors.merge(participants, left_on="subject", right_on="ID", validate="one_to_one")
print(audit.groupby("Gender [F/M]")[["rmse_model", "rmse_baseline"]].agg(["size", "mean"]))
print(audit["Age [years]"].agg(["min", "max"]), audit["Dominant hand [R/L]"].value_counts())
```

Batch inference, using gesture as the example: put test TXT or CSV files in `deploy/gesture/input/`, run the commands below from the repository root and read the results from `deploy/gesture/output/`. [Gesture model card](../results/gesture/classification/model_card.json) · [Gesture container](../deploy/gesture/README.md)

```powershell
docker build -f deploy/gesture/Dockerfile -t emginsight-gesture .
docker compose -f deploy/gesture/docker-compose.yml up --exit-code-from predict
```

Online service: after building and starting the API image, open `http://localhost:8000/docs`; the smoke-test script calls every endpoint and checks the accuracy on the example recording.

```powershell
docker build -f deploy/api/Dockerfile -t emginsight-api .
docker run --rm -p 8000:8000 emginsight-api
python deploy/api/smoke_test.py http://localhost:8000
```

### A.1　Downloading and Placing the Pre-trained Models

[Google Drive: EMGInsight Group 12 pre-trained models](https://drive.google.com/drive/folders/1UaLmpatNoutcHn7pGiuf5C1sZgL2XEny) (viewable by anyone with the link). Keep the original file names, place them at the paths below relative to the repository root, and install the pinned dependencies before loading. The day-to-day force-change model also needs the force-regression file. The three public datasets are obtained from their original publishers.

| Use | File | Place it at | SHA-256 |
| --- | --- | --- | --- |
| Gesture recognition | [gesture_model.joblib](https://drive.google.com/file/d/1GR-fD8QgfWdSVW5AGffKsQ2SuNln3qor/view?usp=drivesdk) | `results/runs/gesture/gesture_model.joblib` | [model card](../results/gesture/classification/model_card.json) |
| Force regression | [force_model.joblib](https://drive.google.com/file/d/1bLJfPPEL9ZJbX1X5hncZGQaLdAbsZMFs/view?usp=drivesdk) | `results/runs/force/force_model.joblib` | [model card](../results/force/regression/model_card.json) |
| Force levels | [force_level_model.joblib](https://drive.google.com/file/d/1C3U-GNPrFwB0PQ65CeoGdKzVpXQ1qtmt/view?usp=drivesdk) | `results/runs/force/force_level_model.joblib` | [model card](../results/force/levels/model_card.json) |
| Day-to-day force change | [force_change_model.joblib](https://drive.google.com/file/d/1sL1ufCrg47JuS34EfA4Rldx-4iijTTsI/view?usp=drivesdk) | `results/runs/force/force_change_model.joblib` | [model card](../results/force/change/model_card.json) |
| Four-muscle fatigue | [fatigue_model.joblib](https://drive.google.com/file/d/1YpuO1k7uT2u4i6PNrKDfJCLMYtkVhzeA/view?usp=drivesdk) | `results/runs/fatigue/full_dataset/fatigue_model.joblib` | [model card](../results/fatigue/full_dataset/model_card.json) |
| Single-channel fatigue | [model.npz](https://drive.google.com/file/d/1tR3aW239ri15WW-WpohogNDxQcS33sGj/view?usp=drivesdk) | `results/runs/fatigue/single_channel_biceps/model.npz` | see below |

SHA-256 of the single-channel fatigue `model.npz`: `76d42b6983dfb16418b7a57ba3003b0f98087773a51933faf676547bf1863870`. In PowerShell, run `Get-FileHash -Algorithm SHA256 <path to the downloaded file>` and compare the output with the value in the table or the model card. The model files are for direct inference; to reproduce the metrics from scratch, retrain with the commands above.

## Appendix B　Members and Contributions

| Member | Main contributions |
| --- | --- |
| Ma Mingyang | Organised the project's development and coordinated tasks and schedule; developed and evaluated the fatigue-classification models; built the two-channel device of Section 7 (hardware and firmware), recorded the measurements and analysed the measured data. |
| Han Yuchen | Led the gesture-recognition direction; carried out the channel-selection and comparison experiments and compiled classification results for different channel counts. |
| Zhou Ying | Reviewed related work, processed the raw EMG data, wrote the project report and prepared its figures. |
| Wei Xin | Led the finger-force direction; implemented the force-regression pipeline and compiled prediction errors and baseline comparisons. |
| Gao Ruiyan | Ran and reproduced the experiments; recorded environments, run times and results; organised the model files and download links on the cloud drive; packaged the Docker images. |
| Li Ji | Developed the web lab and presentation mode, and the device's desktop app (guided recording and live waveform display). |

## Appendix C　Additional Device Figures and Details

![Result page of the desktop app after guided recording](images/pxPUTs3.png)

*Figure C1　The desktop app's result page after S01's recording (interface text in Chinese): the five steps on the left, the leave-one-round-out confusion matrix and each gesture's level relative to rest in the middle, live waveforms on the right. The screenshot was taken after the electrodes were removed, so the lead indicators are red.*

![S01 measured results](../results/hardware/s01_results.png)

*Figure C2　S01 leave-one-round-out results: (a) confusion counts; (b) both channels' log RMS per window, fist and flexion overlap; (c) channel, feature and model comparisons; (d) number of own calibration rounds; (e) window length; (f) accuracy per round. Same command as Figure 10.*

![Activity around the UCI forearm and accuracy of two-electrode pairs](../hardware/docs/figures/uci-two-channel-placement.png)

*Figure C3　(a) Activity at each position around the forearm relative to rest; (b) four-class accuracy of the 28 pairs, the red box is 0° plus 135°; (c) loss of two channels against 8. Evaluated as "calibrate on the same person, then use". Recreate with command G in Appendix A.*

**Comparisons on the same measured person (exploratory; used to locate the bottleneck, not to reselect the model).**

| Comparison | Leave-one-round-out accuracy | Interpretation |
| --- | --- | --- |
| Features | log RMS only 69.9%; RMS+MAV+WL 85.8%; adding ZC and SSC 86.2%; adding mean and median frequency 86.0% | MAV and WL are essential; frequency features bring no clear gain |
| Models | LDA 85.8%, random forest 86.9%, SVM 83.7%, kNN 82.0%, logistic regression 78.9% | Complex models bring no clear advantage; LDA fits quickly and suits on-site calibration |
| Window length | 100 ms 84.2%, 200 ms 85.8%, 400 ms 87.2% | Longer windows are slightly steadier, but each decision waits 200 ms longer |
| Own training rounds | 1 round 83.7% on average (54.2%–92.0%), 2 rounds 86.3%, 3 rounds 86.7%, 4 rounds 85.8% | With 1 round, results depend on how well that round went; mostly saturated after 2 |
| Device engineering | Live waveforms on the on-board screen (LVGL) put core 0 at 51%–66% load and doubled sampling latency | On-board waveforms dropped; live display moved to the desktop app |

**How the simulated users are generated.** Surface EMG is treated as zero-mean Gaussian noise whose amplitude follows muscle activation (Hogan and Mann, 1980). For each gesture and channel of each simulated user, a new random signal is generated from S01's measured amplitude (with the noise floor removed) and the spectrum of the dorsal channel, then multiplied by personal factors. The size of the between-person differences is taken from the spread of the 35 real UCI participants at the same two positions: log standard deviation 0.48 for channel gain and 0.47 for the gesture pattern; on top of this come up to 25% channel crosstalk, spectral shifts, and good, fair or poor contact noise (probabilities 55%, 30% and 15%). Within-person variation between rounds, reaction time and the onset transient of extension are also taken from S01. Check: generating 10 times from S01's own parameters gives leave-one-round-out accuracy of 89.6% ± 2.2% against the measured 85.8%, so the simulation is slightly optimistic. Every `meta.json` is marked `"synthetic": true`. [Simulation code](../hardware/tools/analysis/simulate_users.py) · [Experiment code](../hardware/tools/analysis/device_experiments.py) · [All metrics](../results/hardware/metrics.json)
