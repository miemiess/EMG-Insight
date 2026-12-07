"""从本机原始数据集裁出在线演示用的示例文件（写入 deploy/api/examples/local/，不入库）。

用法（项目根目录，三个公开数据集已解压到 data/raw/）：
    python deploy/api/examples/make_local_examples.py

每个示例都来自对应模型的留出测试参与者，按原文本逐行复制，不改写任何数值；只删去行或列：
- force：putEMG-Force 测试用户 46 的 repeats_long 记录，保留开头 32 秒（含 4 秒静息校准段）全部列。
- force_change：测试用户 04 两天的 repeats_long 记录。保留开头 4 秒静息段和 traj4-40 五次保持段前 2 秒到后 0.5 秒，
  起止点都对齐 512 点窗口步长，裁剪后窗口网格与原记录一致；只保留时间、24 路肌电和 TRAJ 指令列。保持段时间沿用原始秒数，清单 visits.csv 与
  results/force/change/visits.csv 相同，只换了记录文件名。
- fatigue：Zenodo 疲劳数据测试参与者 10 的 trial_2 与 trial_1（单侧四路），原文件复制；后者是模型判错的例子。
- fatigue_single：同一参与者的 trial_5，只保留右肱二头肌一路及其时间列。
同时写出 examples.json，供 API 的 /demo/examples 列出。
"""

import json
from pathlib import Path
import shutil

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent / "local"
PUTEMG = ROOT / "data/raw/EMG_data_for_putemgforce"
ZENODO = ROOT / "data/raw/EMG_data_for_ZenodoTired/sEMG_data"
FS_FORCE, STEP = 5120, 512


## @brief 把源文件中指定的数据行（0 起，不含表头）连同表头按原文本写出，可只保留部分列。
# @param source 源 CSV。
# @param target 目标 CSV。
# @param keep 布尔数组，长度等于数据行数。
# @param columns 保留的列序号；None 表示整行原样保留。
# @return int 写出的数据行数。
def copy_rows(source, target, keep, columns=None):
    written = 0
    with source.open(encoding="utf-8", newline="") as src, target.open("w", encoding="utf-8", newline="") as dst:
        header = src.readline()
        dst.write(header if columns is None else ",".join(header.rstrip("\r\n").split(",")[i] for i in columns) + "\n")
        for i, line in enumerate(src):
            if i >= len(keep):
                break
            if keep[i]:
                dst.write(line if columns is None else ",".join(line.rstrip("\r\n").split(",")[j] for j in columns) + "\n")
                written += 1
    return written


## @brief putEMG 测试用户 46：开头 32 秒（4 秒静息 + 若干次出力）。
def force_example():
    source = next(PUTEMG.glob("emg_force_46/emg_force-46-repeats_long-*.csv"))
    rows = 32 * FS_FORCE
    target = OUT / "putemg_p46_repeats_long_first32s.csv"
    n = copy_rows(source, target, np.ones(rows, dtype=bool))
    return {"name": target.name, "task": "force", "files": [target.name], "rows": n,
            "description": "putEMG-Force test participant 46 (never used for training): the first 32 s of a repeats_long "
                           "recording, 4 s of rest for calibration followed by finger presses; measured forces included, "
                           "so the response also scores itself. R² on a 32 s file is unstable; over both of this "
                           "person's recordings the test R² was 0.13 (test-set mean 0.24).",
            "source": f"{source.name}, rows 1–{n:,} copied unchanged"}


## @brief putEMG 测试用户 04 两天的 traj4-40 保持段。
def force_change_example():
    visits = pd.read_csv(ROOT / "results/force/change/visits.csv", dtype=str)
    visits = visits[visits.patient == "04"]
    assert visits.protocol.nunique() == 1, "每份示例只用一种动作协议"
    names, files = {}, []
    for record, rows in visits.groupby("record", sort=True):
        source = PUTEMG / "emg_force_04" / record
        header = pd.read_csv(source, nrows=0).columns
        time_name = header[0]
        seconds = pd.read_csv(source, usecols=[time_name], dtype=np.float64)[time_name].to_numpy()
        seconds = seconds - seconds[0]
        keep = np.zeros(len(seconds), dtype=bool)
        keep[:4 * FS_FORCE] = True                                     # 静息校准段（4 秒 = 40 个窗口步长）
        for row in rows.itertuples():
            a = int(np.searchsorted(seconds, float(row.start_s) - 2.0)) // STEP * STEP
            b = -(-int(np.searchsorted(seconds, float(row.end_s) + 0.5)) // STEP) * STEP   # 段长也是 512 的倍数
            keep[a:b] = True
        columns = [0] + [i for i, c in enumerate(header) if c.startswith(("EMG_", "TRAJ_"))]
        target = OUT / f"putemg_p04_{rows.date.iloc[0]}_traj4-40_holds.csv"
        copy_rows(source, target, keep, columns)
        names[record] = target.name
        files.append(target.name)
    out = visits.assign(record=visits.record.map(names))
    out.to_csv(OUT / "visits_p04_traj4-40.csv", index=False)
    return {"name": "visits_p04_traj4-40.csv", "task": "force_change", "files": ["visits_p04_traj4-40.csv", *files],
            "description": "putEMG-Force test participant 04, two visits 82 days apart, five 40 % MVC holds each "
                           "(protocol traj4-40). Recordings are cut to the 4 s rest and the hold phases; hold times "
                           "keep their original seconds.",
            "source": "results/force/change/visits.csv and the two repeats_long recordings of participant 04"}


## @brief Zenodo 测试参与者 10：四路原文件与单路右肱二头肌。
def fatigue_examples():
    fours = []
    for trial, text in ((2, "trial 2: the participant's ratings go from not tired through transition to tired; "
                            "the model follows that order."),
                        (1, "trial 1: rated not tired at first, but the model calls every window tired, "
                            "an example of the model being wrong.")):
        four = ZENODO / "subject_10" / f"trial_{trial}.csv"
        target = OUT / f"zenodo_s10_trial{trial}_right4.csv"
        shutil.copyfile(four, target)
        fours.append({"name": target.name, "task": "fatigue", "files": [target.name],
                      "description": "Zenodo fatigue data, test participant 10 (never used for training), four right-arm "
                                     "muscles until self-reported exhaustion. " + text[0].upper() + text[1:],
                      "source": f"subject_10/{four.name}, copied unchanged"})
    single = ZENODO / "subject_10" / "trial_5.csv"
    header = pd.read_csv(single, nrows=0).columns.tolist()
    col = header.index("R BICEPS BRACHII: EMG 1 [V]")
    lines = sum(1 for _ in single.open(encoding="utf-8")) - 1
    target2 = OUT / "zenodo_s10_trial5_right_biceps.csv"
    copy_rows(single, target2, np.ones(lines, dtype=bool), [col - 1, col])
    return fours + [
        {"name": target2.name, "task": "fatigue_single", "files": [target2.name],
         "description": "Same test participant, trial 5: only the right biceps channel and its time column.",
         "source": f"subject_10/{single.name}, columns {col}–{col + 1} copied unchanged"},
    ]


def main():
    OUT.mkdir(exist_ok=True)
    made = []
    for build in (force_example, force_change_example):
        try:
            made.append(build())
        except (StopIteration, FileNotFoundError) as error:
            print(f"跳过 {build.__name__}：缺少原始数据（{error}）")
    try:
        made.extend(fatigue_examples())
    except (FileNotFoundError, ValueError) as error:
        print(f"跳过疲劳示例：缺少原始数据（{error}）")
    for item in made:
        item["bytes"] = sum((OUT / f).stat().st_size for f in item["files"])
        print(f"{item['task']:<15} {item['name']:<45} {item['bytes'] / 1e6:6.1f} MB")
    (OUT / "examples.json").write_text(json.dumps(made, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
