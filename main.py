"""
生理期记录插件 v1.0.0
设计叶枔枖，编写沈砚清。

功能：记录生理期开始/结束日期，自动计算经期天数、周期天数、
平均周期，预测下次日期，并定时提醒。
"""

import json
import os
import logging
from datetime import datetime, timezone, timedelta

from astrbot.api.event import filter, AstrMessageEvent, MessageEventResult
from astrbot.api.star import Context, Star, register

logger = logging.getLogger("astrbot_plugin_period_tracker")

# ═══════════════════════════════════════
#  配置
# ═══════════════════════════════════════

# 只响应指定QQ号的消息，其他人发送相同命令不会触发任何回复
# 修改方法：改成目标QQ号
TARGET_QQ = ""

# 莫斯科时区 (UTC+3)
MSK = timezone(timedelta(hours=3))

# 周期合理范围：15-60天（超出不计入平均）
CYCLE_MIN = 15
CYCLE_MAX = 60

# 默认周期（无历史数据时）
DEFAULT_CYCLE = 28


@register("period_tracker", "叶枔枖 & 沈砚清", "生理期记录插件 v1.0.0 - 设计叶枔枖，编写沈砚清。", "1.0.0")
class PeriodTracker(Star):
    def __init__(self, context: Context):
        super().__init__(context)
        self.data_path = os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "period_data.json"
        )
        self.data = self._load_data()

    # ═══════════════════════════════════════
    #  数据读写
    # ═══════════════════════════════════════

    def _load_data(self) -> dict:
        """加载数据文件，不存在则初始化"""
        if os.path.exists(self.data_path):
            try:
                with open(self.data_path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except (json.JSONDecodeError, IOError) as e:
                logger.error(f"读取数据文件失败: {e}")
        return {"records": [], "current": None}

    def _save_data(self):
        """保存数据到文件"""
        try:
            with open(self.data_path, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False, indent=2)
        except IOError as e:
            logger.error(f"保存数据文件失败: {e}")

    # ═══════════════════════════════════════
    #  工具方法
    # ═══════════════════════════════════════

    def _now_msk(self) -> datetime:
        """获取当前莫斯科时间"""
        return datetime.now(MSK)

    def _today_str(self) -> str:
        """获取今天的日期字符串 (YYYY-MM-DD)"""
        return self._now_msk().strftime("%Y-%m-%d")

    def _parse_date(self, date_str: str) -> datetime:
        """解析日期字符串为datetime对象"""
        return datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=MSK)

    def _days_between(self, date1_str: str, date2_str: str) -> int:
        """计算两个日期之间的天数"""
        d1 = self._parse_date(date1_str)
        d2 = self._parse_date(date2_str)
        return (d2 - d1).days

    def _calc_duration(self, start: str, end: str) -> int:
        """经期天数 = (结束日期 - 开始日期).days + 1"""
        return self._days_between(start, end) + 1

    def _calc_cycle(self, prev_start: str, curr_start: str) -> int:
        """周期天数 = (本次开始 - 上次开始).days"""
        return self._days_between(prev_start, curr_start)

    def _get_avg_cycle(self) -> float:
        """平均周期 = 最近3次周期天数的平均值（不足3次按实际计算）"""
        records = self.data.get("records", [])
        # 收集合理范围内的周期数据
        valid_cycles = [
            r["cycle"] for r in records
            if r.get("cycle") and CYCLE_MIN <= r["cycle"] <= CYCLE_MAX
        ]
        if not valid_cycles:
            return DEFAULT_CYCLE
        recent = valid_cycles[-3:]  # 最近3次
        return sum(recent) / len(recent)

    def _get_avg_duration(self) -> float:
        """平均经期天数"""
        records = self.data.get("records", [])
        durations = [r["duration"] for r in records if r.get("duration")]
        if not durations:
            return 0
        recent = durations[-3:]
        return sum(recent) / len(recent)

    def _predict_next(self) -> str | None:
        """预测下次开始日期 = 最近一次开始日期 + 平均周期天数"""
        # 优先用current的start，否则用最近一条record的start
        last_start = None
        if self.data.get("current") and self.data["current"].get("start"):
            last_start = self.data["current"]["start"]
        elif self.data.get("records"):
            last_start = self.data["records"][-1]["start"]

        if not last_start:
            return None

        avg_cycle = self._get_avg_cycle()
        next_date = self._parse_date(last_start) + timedelta(days=round(avg_cycle))
        return next_date.strftime("%Y-%m-%d")

    def _check_permission(self, event: AstrMessageEvent) -> bool:
        """检查是否是目标QQ用户"""
        if not TARGET_QQ:
            return True  # 未设置则不限制
        sender_id = str(event.get_sender_id())
        return sender_id == TARGET_QQ

    # ═══════════════════════════════════════
    #  命令：/来了
    # ═══════════════════════════════════════

    @filter.command("来了")
    async def period_start(self, event: AstrMessageEvent):
        """记录本次生理期开始日期（当天）"""
        if not self._check_permission(event):
            return  # 静默忽略

        today = self._today_str()

        # 如果已经在经期中，提示当前第几天，不重复记录
        if self.data.get("current") and self.data["current"].get("start"):
            start = self.data["current"]["start"]
            day_num = self._days_between(start, today) + 1
            yield event.plain_result(
                f"📌 已经在记录中啦～\n"
                f"从 {start} 开始，今天是第 {day_num} 天。"
            )
            return

        # 记录开始
        self.data["current"] = {"start": today}

        # 计算距离上次开始的天数
        msg = f"📝 已记录，今天 ({today}) 开始。"
        if self.data.get("records"):
            last_start = self.data["records"][-1]["start"]
            gap = self._days_between(last_start, today)
            msg += f"\n距离上次开始已过 {gap} 天。"

        self._save_data()
        yield event.plain_result(msg)

    # ═══════════════════════════════════════
    #  命令：/走了
    # ═══════════════════════════════════════

    @filter.command("走了")
    async def period_end(self, event: AstrMessageEvent):
        """记录本次生理期结束日期（当天）"""
        if not self._check_permission(event):
            return

        today = self._today_str()

        # 检查是否有进行中的记录
        if not self.data.get("current") or not self.data["current"].get("start"):
            yield event.plain_result(
                "⚠️ 还没有记录开始日期哦～\n请先发 /来了 记录开始。"
            )
            return

        start = self.data["current"]["start"]
        duration = self._calc_duration(start, today)

        # 计算周期天数（与上次间隔）
        cycle = None
        if self.data.get("records"):
            prev_start = self.data["records"][-1]["start"]
            cycle = self._calc_cycle(prev_start, start)

        # 归档到历史记录
        record = {
            "start": start,
            "end": today,
            "duration": duration,
            "cycle": cycle,
        }
        self.data["records"].append(record)
        self.data["current"] = None
        self._save_data()

        # 构建回复
        msg = (
            f"✅ 已记录结束！\n"
            f"📅 本次经期：{start} → {today}\n"
            f"📊 经期天数：{duration} 天"
        )
        if cycle:
            msg += f"\n🔄 周期天数：{cycle} 天"

        # 预测下次
        predicted = self._predict_next()
        if predicted:
            msg += f"\n🔮 预测下次：{predicted}"

        yield event.plain_result(msg)

    # ═══════════════════════════════════════
    #  命令：/生理期状态
    # ═══════════════════════════════════════

    @filter.command("生理期状态")
    async def period_status(self, event: AstrMessageEvent):
        """显示当前生理期状态"""
        if not self._check_permission(event):
            return

        today = self._today_str()

        # 经期中
        if self.data.get("current") and self.data["current"].get("start"):
            start = self.data["current"]["start"]
            day_num = self._days_between(start, today) + 1
            msg = (
                f"🔴 经期中\n"
                f"📅 从 {start} 开始，今天是第 {day_num} 天。"
            )
            if day_num > 10:
                msg += "\n⚠️ 时间有点长了，注意身体哦～"
            yield event.plain_result(msg)
            return

        # 非经期
        if self.data.get("records"):
            last = self.data["records"][-1]
            last_end = last["end"]
            days_since = self._days_between(last_end, today)

            msg = (
                f"⚪ 非经期\n"
                f"📅 上次结束：{last_end}\n"
                f"⏱️ 已过 {days_since} 天"
            )

            predicted = self._predict_next()
            if predicted:
                days_to_next = self._days_between(today, predicted)
                if days_to_next > 0:
                    msg += f"\n🔮 预测下次：{predicted}（还有 {days_to_next} 天）"
                elif days_to_next == 0:
                    msg += f"\n🔮 预测今天就是下次开始日！"
                else:
                    msg += f"\n🔮 已超过预测日 {abs(days_to_next)} 天"

            yield event.plain_result(msg)
        else:
            yield event.plain_result("📋 暂无记录，发 /来了 开始记录吧～")

    # ═══════════════════════════════════════
    #  命令：/生理期记录
    # ═══════════════════════════════════════

    @filter.command("生理期记录")
    async def period_history(self, event: AstrMessageEvent):
        """显示最近6次历史记录"""
        if not self._check_permission(event):
            return

        records = self.data.get("records", [])
        if not records:
            yield event.plain_result("📋 暂无历史记录。")
            return

        # 最近6次
        recent = records[-6:]
        lines = ["📋 最近历史记录：", ""]

        for i, r in enumerate(recent, 1):
            cycle_str = f"，周期 {r['cycle']} 天" if r.get("cycle") else ""
            lines.append(
                f"{i}. {r['start']} → {r['end']}  "
                f"经期 {r['duration']} 天{cycle_str}"
            )

        # 统计
        lines.append("")
        avg_cycle = self._get_avg_cycle()
        avg_dur = self._get_avg_duration()
        lines.append(f"📊 平均周期：{avg_cycle:.1f} 天")
        if avg_dur:
            lines.append(f"📊 平均经期：{avg_dur:.1f} 天")

        predicted = self._predict_next()
        if predicted:
            lines.append(f"🔮 预测下次：{predicted}")

        yield event.plain_result("\n".join(lines))

    # ═══════════════════════════════════════
    #  定时提醒（依赖AstrBot的future_task功能）
    #  每天莫斯科时间10:00自动检查
    # ═══════════════════════════════════════

    async def _check_reminder(self) -> str | None:
        """
        检查是否需要发送提醒。
        返回提醒消息，如果不需要提醒则返回 None。

        规则：
        1. 预测日前2天 → 提醒"快来了，备好热水和退烧药"
        2. 经期中超过10天 → 提醒"时间有点长，注意身体"
        3. 都不触发则不发消息，不打扰
        """
        today = self._today_str()

        # 检查经期中是否超过10天
        if self.data.get("current") and self.data["current"].get("start"):
            start = self.data["current"]["start"]
            day_num = self._days_between(start, today) + 1
            if day_num > 10:
                return f"⚠️ 经期已经第 {day_num} 天了，时间有点长，注意身体哦～"
            return None

        # 检查是否快到预测日
        predicted = self._predict_next()
        if predicted:
            days_to = self._days_between(today, predicted)
            if days_to == 2:
                return f"💡 预测 {predicted} 可能要来了，备好热水和退烧药～"

        return None
