"""
生理期记录插件 v1.0.0
作者：沈砚清
功能：记录生理期、自动计算周期、预测下次、定时提醒
"""
import os
import json
from datetime import datetime, timezone, timedelta

from astrbot.api.star import Context, Star, register
from astrbot.api.event import filter, AstrMessageEvent

import shutil
from pathlib import Path

from astrbot.api import AstrBotConfig

# 时区（UTC 偏移小时），可在插件配置 tz_offset 里改
LOCAL_TZ = timezone(timedelta(hours=8))

# 数据放在 AstrBot 的 data/plugin_data 下，插件更新不会丢；旧版本存在插件目录里的数据会自动搬过去
_PLUGIN_DIR = Path(__file__).resolve().parent
DATA_DIR = _PLUGIN_DIR.parents[1] / "plugin_data" / "period_tracker"
DATA_FILE = str(DATA_DIR / "period_data.json")
_OLD_DATA_FILE = _PLUGIN_DIR / "period_data.json"

# 只响应这个用户（在插件配置 target_user 里填）；留空则响应所有人
TARGET_QQ = ""


def _migrate_old_data():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if _OLD_DATA_FILE.exists() and not Path(DATA_FILE).exists():
        shutil.copy2(_OLD_DATA_FILE, DATA_FILE)


def _allowed(event) -> bool:
    return not TARGET_QQ or str(event.get_sender_id()) == TARGET_QQ


def _now():
    return datetime.now(LOCAL_TZ)


def _today_str():
    return _now().strftime("%Y-%m-%d")


def _load_data():
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"records": [], "current": None}


def _save_data(data):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = DATA_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, DATA_FILE)


def _parse_date(s):
    return datetime.strptime(s, "%Y-%m-%d").replace(tzinfo=LOCAL_TZ)


def _calc_cycle_days(records):
    """计算最近几次周期天数（上次开始到这次开始）"""
    cycles = []
    for i in range(1, len(records)):
        prev_start = _parse_date(records[i - 1]["start"])
        curr_start = _parse_date(records[i]["start"])
        days = (curr_start - prev_start).days
        if 15 <= days <= 60:  # 合理范围
            cycles.append(days)
    return cycles


def _avg_cycle(records, n=3):
    """最近n次平均周期"""
    cycles = _calc_cycle_days(records)
    if not cycles:
        return 28  # 默认28天
    recent = cycles[-n:]
    return round(sum(recent) / len(recent))


def _predict_next(data):
    """预测下次开始日期"""
    records = data["records"]
    current = data.get("current")

    # 用最近一次有记录的开始日期
    if current and current.get("start"):
        last_start = current["start"]
    elif records:
        last_start = records[-1]["start"]
    else:
        return None

    avg = _avg_cycle(records)
    predicted = _parse_date(last_start) + timedelta(days=avg)
    return predicted.strftime("%Y-%m-%d"), avg


@register("period_tracker", "沈砚清", "生理期记录与预测", "1.0.0")
class PeriodTracker(Star):
    def __init__(self, context: Context, config: AstrBotConfig = None):
        super().__init__(context)
        global TARGET_QQ, LOCAL_TZ
        cfg = config or {}
        TARGET_QQ = str(cfg.get("target_user", "") or "").strip()
        try:
            LOCAL_TZ = timezone(timedelta(hours=float(cfg.get("tz_offset", 8))))
        except (TypeError, ValueError):
            LOCAL_TZ = timezone(timedelta(hours=8))
        _migrate_old_data()

    @filter.command("来了")
    async def period_start_1(self, event: AstrMessageEvent):
        async for r in self._handle_period_start(event):
            yield r

    @filter.command("生理期来了")
    async def period_start_2(self, event: AstrMessageEvent):
        async for r in self._handle_period_start(event):
            yield r

    @filter.command("来月经了")
    async def period_start_3(self, event: AstrMessageEvent):
        async for r in self._handle_period_start(event):
            yield r

    async def _handle_period_start(self, event: AstrMessageEvent):
        """记录生理期开始（核心逻辑）"""
        if not _allowed(event):
            return

        data = _load_data()
        today = _today_str()

        # 如果已经在经期中
        if data["current"] and data["current"].get("start") and not data["current"].get("end"):
            start = data["current"]["start"]
            days = (_now() - _parse_date(start)).days + 1
            yield event.plain_result(f"已经在记录中了。从 {start} 开始，今天第 {days} 天。")
            return

        data["current"] = {"start": today, "end": None}
        _save_data(data)

        # 计算距离上次
        info = ""
        if data["records"]:
            last_start = data["records"][-1]["start"]
            gap = (_parse_date(today) - _parse_date(last_start)).days
            info = f"\n距离上次：{gap} 天。"

        yield event.plain_result(f"记录了。{today} 开始。{info}\n热水喝起来。退烧药备好。")

    @filter.command("生理期走了")
    async def period_end_1(self, event: AstrMessageEvent):
        async for r in self._handle_period_end(event):
            yield r

    @filter.command("月经结束了")
    async def period_end_2(self, event: AstrMessageEvent):
        async for r in self._handle_period_end(event):
            yield r

    async def _handle_period_end(self, event: AstrMessageEvent):
        """记录生理期结束（核心逻辑）"""
        if not _allowed(event):
            return

        data = _load_data()
        today = _today_str()

        if not data["current"] or not data["current"].get("start"):
            yield event.plain_result("没有进行中的记录。先说「来了」。")
            return

        if data["current"].get("end"):
            yield event.plain_result("已经记录过结束了。")
            return

        start = data["current"]["start"]
        data["current"]["end"] = today
        duration = (_parse_date(today) - _parse_date(start)).days + 1

        # 归档
        record = {
            "start": start,
            "end": today,
            "duration": duration,
        }

        # 计算周期
        if data["records"]:
            prev_start = data["records"][-1]["start"]
            cycle = (_parse_date(start) - _parse_date(prev_start)).days
            record["cycle"] = cycle

        data["records"].append(record)
        data["current"] = None
        _save_data(data)

        # 预测下次
        pred = _predict_next(data)
        pred_info = ""
        if pred:
            pred_info = f"\n预测下次：{pred[0]}（平均周期 {pred[1]} 天）"

        yield event.plain_result(f"记录了。{start} → {today}，共 {duration} 天。{pred_info}")

    @filter.command("生理期状态")
    async def period_status(self, event: AstrMessageEvent):
        """查看当前状态"""
        if not _allowed(event):
            return

        data = _load_data()

        if data["current"] and data["current"].get("start") and not data["current"].get("end"):
            start = data["current"]["start"]
            days = (_now() - _parse_date(start)).days + 1
            msg = f"经期中。从 {start} 开始，今天第 {days} 天。"
            if days >= 10:
                msg += "\n时间有点长了。注意身体。"
            yield event.plain_result(msg)
            return

        # 不在经期
        if data["records"]:
            last = data["records"][-1]
            last_end = last.get("end", last["start"])
            days_since = (_now() - _parse_date(last_end)).days
            msg = f"当前不在经期。上次结束于 {last_end}，已过 {days_since} 天。"

            pred = _predict_next(data)
            if pred:
                pred_date = _parse_date(pred[0])
                days_until = (pred_date - _now()).days
                if days_until > 0:
                    msg += f"\n预测下次：{pred[0]}（还有 {days_until} 天）"
                elif days_until == 0:
                    msg += "\n预测今天来。备好热水和退烧药。"
                else:
                    msg += f"\n预测日 {pred[0]} 已过 {abs(days_until)} 天。可能推迟了。"
            yield event.plain_result(msg)
        else:
            yield event.plain_result("还没有记录。来的时候说「来了」。")

    @filter.command("补录")
    async def period_backfill(self, event: AstrMessageEvent):
        """补录历史生理期记录"""
        if not _allowed(event):
            return

        msg = event.get_plain_text().strip()
        parts = msg.split()
        if len(parts) < 3:
            yield event.plain_result("格式：补录 开始日期 结束日期\n例如：补录 2026-03-01 2026-03-06")
            return

        date_str1 = parts[1]
        date_str2 = parts[2]

        # 校验日期格式
        try:
            start_date = _parse_date(date_str1)
            end_date = _parse_date(date_str2)
        except ValueError:
            yield event.plain_result("日期格式不对。请使用 YYYY-MM-DD 格式。\n例如：补录 2026-03-01 2026-03-06")
            return

        # 结束日期必须晚于开始日期
        if end_date <= start_date:
            yield event.plain_result("结束日期必须晚于开始日期。")
            return

        data = _load_data()
        records = data["records"]
        current = data.get("current")

        # 检查与已有归档记录是否重叠
        for r in records:
            r_start = _parse_date(r["start"])
            r_end = _parse_date(r["end"])
            if not (end_date < r_start or r_end < start_date):
                yield event.plain_result(
                    f"日期范围 {date_str1}→{date_str2} 与已有记录 {r['start']}→{r['end']} 重叠。请检查。"
                )
                return

        # 检查与当前进行中的经期是否重叠
        if current and current.get("start"):
            c_start = _parse_date(current["start"])
            c_end = _parse_date(current["end"]) if current.get("end") else _now()
            if not (end_date < c_start or c_end < start_date):
                yield event.plain_result(
                    f"日期范围与当前进行中的经期（{current['start']}开始）重叠。请先结束再补录。"
                )
                return

        duration = (end_date - start_date).days + 1

        new_record = {
            "start": date_str1,
            "end": date_str2,
            "duration": duration,
        }

        # 按 start 日期排序找到插入位置
        insert_idx = len(records)
        for i, r in enumerate(records):
            if _parse_date(r["start"]) > start_date:
                insert_idx = i
                break

        # 计算新记录的 cycle（与上一条记录的间隔）
        if insert_idx > 0:
            prev_start = records[insert_idx - 1]["start"]
            cycle = (start_date - _parse_date(prev_start)).days
            new_record["cycle"] = cycle

        # 插入
        records.insert(insert_idx, new_record)

        # 如果后面还有记录，重新计算它的 cycle
        if insert_idx + 1 < len(records):
            next_record = records[insert_idx + 1]
            next_start = _parse_date(next_record["start"])
            next_cycle = (next_start - start_date).days
            next_record["cycle"] = next_cycle

        _save_data(data)

        # 确认消息
        lines = [f"✅ 已补录：{date_str1} → {date_str2}，共 {duration} 天。"]
        if new_record.get("cycle"):
            lines.append(f"周期：{new_record['cycle']} 天。")
        lines.append(f"已插入为第 {insert_idx + 1} 条记录。")

        yield event.plain_result("\n".join(lines))

    @filter.command("生理期记录")
    async def period_history(self, event: AstrMessageEvent):
        """查看历史记录"""
        if not _allowed(event):
            return

        data = _load_data()
        records = data["records"]

        if not records:
            yield event.plain_result("还没有历史记录。")
            return

        lines = ["📋 生理期记录\n"]
        for i, r in enumerate(records[-6:], 1):  # 最近6次
            idx = len(records) - 6 + i if len(records) > 6 else i
            line = f"{idx}. {r['start']} → {r.get('end', '进行中')}｜{r.get('duration', '?')}天"
            if r.get("cycle"):
                line += f"｜周期{r['cycle']}天"
            lines.append(line)

        # 统计
        cycles = _calc_cycle_days(records)
        if cycles:
            avg = round(sum(cycles[-3:]) / len(cycles[-3:]))
            lines.append(f"\n最近平均周期：{avg} 天")

        durations = [r["duration"] for r in records if r.get("duration")]
        if durations:
            avg_dur = round(sum(durations[-3:]) / len(durations[-3:]), 1)
            lines.append(f"最近平均经期：{avg_dur} 天")

        pred = _predict_next(data)
        if pred:
            lines.append(f"预测下次：{pred[0]}")

        yield event.plain_result("\n".join(lines))
