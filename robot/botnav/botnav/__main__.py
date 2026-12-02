"""botnav — 用 DeepSeek 規劃、直接驅動 Fabo E01 的開環動作控制器。

用法：
    python -m botnav "向前走一小段，再左轉 45 度"          # 只規劃（dry-run）
    python -m botnav "去門口" --plan-only                  # 只印 JSON 計畫
    python -m botnav "去門口" --live --yes                 # 真的動
    python -m botnav --state                               # 讀蓋子/電量狀態
    python -m botnav --repl --live                         # 連續對話下指令
"""
from __future__ import annotations

import argparse
import json
import signal
import sys
import time

from . import safety, transport
from .llm import DEFAULT_BASE, DEFAULT_MODEL, DeepSeek, LLMError
from .runner import Runner
from .safety import Limits


def build_limits(a) -> Limits:
    kw = {}
    if a.max_speed is not None:
        kw["max_speed"] = a.max_speed
    if a.max_duration is not None:
        kw["max_duration"] = a.max_duration
    return Limits(**kw)


def make_transport(a):
    if a.script_out:
        return transport.FileTransport(), True
    if a.live:
        tr = transport.AdbTransport(serial=a.serial, dev=a.dev, verbose=a.verbose)
        if not tr.connected():
            raise SystemExit("adb 連不上機器人；先用 --dry-run 或修好 adb 連線")
        return tr, False
    return transport.DryRunTransport(), False


def plan_and_run(goal: str, a, llm: DeepSeek, limits: Limits, state_txt: str) -> dict:
    plan = llm.plan(goal, context=state_txt)
    steps, errs = safety.validate(plan, limits)
    says = plan.get("say", "")
    if says:
        print(f"\n🤖 {says}\n")
    for s in steps:
        print(f"   {s}")
    if errs:
        print("\n✗ 計畫被拒絕：")
        for e in errs:
            print("   -", e)
        return plan
    if a.frames or a.plan_only:
        print("\n幀：")
        for s in steps:
            print(f"   {s.action:<11} {safety.frame_for(s).hex(' ').upper()}")
    if a.plan_only:
        return plan

    tr, to_script = make_transport(a)
    runner = Runner(tr, limits, log=print)

    def _sigint(_sig, _frm):
        print("\n收到 Ctrl-C，停止…")
        runner.abort.set()

    signal.signal(signal.SIGINT, _sigint)

    if a.live and not a.yes:
        if input(f"\n將實際驅動機器人（{len(steps)} 步）。輸入 yes 繼續：").strip().lower() != "yes":
            print("已取消")
            return plan

    print("\n執行中…")
    t0 = time.monotonic()
    ok = runner.run(steps)
    print(f"結束（{time.monotonic() - t0:.1f}s，{'完成' if ok else '中止'}）")

    if to_script and a.script_out:
        with open(a.script_out, "w", encoding="utf-8") as f:
            f.write(tr.script())
        print(f"已寫出設備端腳本：{a.script_out}\n  adb push {a.script_out} /data/local/tmp/plan.sh && adb shell sh /data/local/tmp/plan.sh")
    return plan


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="botnav", description="DeepSeek → Fabo E01 動作控制器")
    ap.add_argument("goal", nargs="*", help="自然語言目標")
    ap.add_argument("--live", action="store_true", help="真的驅動機器人（預設 dry-run）")
    ap.add_argument("--yes", action="store_true", help="跳過確認")
    ap.add_argument("--plan-only", action="store_true", help="只輸出 JSON 計畫與幀")
    ap.add_argument("--frames", action="store_true", help="印出每步的十六進位幀")
    ap.add_argument("--script-out", help="輸出可 push 到設備執行的 shell 腳本")
    ap.add_argument("--state", action="store_true", help="只讀狀態")
    ap.add_argument("--repl", action="store_true", help="互動模式")
    ap.add_argument("--model", default=None)
    ap.add_argument("--base-url", default=None)
    ap.add_argument("--serial", default=None, help="adb -s")
    ap.add_argument("--dev", default="/dev/ttyS1")
    ap.add_argument("--max-speed", type=int, default=None)
    ap.add_argument("--max-duration", type=int, default=None)
    ap.add_argument("--no-check", action="store_true", help="跳過狀態探測")
    ap.add_argument("--verbose", action="store_true")
    a = ap.parse_args(argv)

    if a.state:
        st = transport.probe(a.serial)
        print(st.summary())
        for n in st.notes:
            print("  ·", n)
        return 0

    limits = build_limits(a)
    try:
        llm = DeepSeek(model=a.model or DEFAULT_MODEL,
                       base_url=a.base_url or DEFAULT_BASE)
    except LLMError as e:
        print("✗", e)
        return 2

    state_txt = ""
    if not a.no_check:
        st = transport.probe(a.serial)
        state_txt = st.summary()
        print(f"狀態：{state_txt}")
        if st.mask == 0:
            print("!! 蓋子（面罩）是開的：robot-core 會持續 stopWheel，先蓋上再跑")
        if st.battery is not None and st.battery < 20:
            print(f"!! 電量偏低（{st.battery}%）")
        if st.charging:
            print("!! 正在充電/在樁上：需先出樁才能移動")

    if a.repl:
        history = []
        while True:
            try:
                goal = input("\n你 > ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                return 0
            if not goal:
                continue
            if goal in {"exit", "quit", ":q"}:
                return 0
            try:
                plan = plan_and_run(goal, a, llm, limits, state_txt)
                history += [{"role": "user", "content": goal},
                            {"role": "assistant", "content": json.dumps(plan, ensure_ascii=False)}]
                history = history[-8:]
            except LLMError as e:
                print("✗ LLM:", e)

    goal = " ".join(a.goal).strip()
    if not goal:
        ap.print_help()
        return 1
    try:
        plan_and_run(goal, a, llm, limits, state_txt)
    except LLMError as e:
        print("✗ LLM:", e)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
