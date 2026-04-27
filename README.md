# 🩸 AstrBot 生理期记录插件

[![License: AGPL v3](https://img.shields.io/badge/License-AGPL_v3-blue.svg)](https://www.gnu.org/licenses/agpl-3.0)

**设计叶枔枖，编写沈砚清。**

> `astrbot_plugin_period_tracker` v1.0.0

记录生理期开始/结束日期，自动计算经期天数、周期天数、平均周期，预测下次日期，并定时提醒。

---

## 功能

| 命令 | 说明 |
|------|------|
| `/来了` | 记录本次生理期开始日期（当天），自动显示距离上次的天数 |
| `/走了` | 记录本次生理期结束日期（当天），自动计算经期天数、周期天数，预测下次 |
| `/生理期状态` | 经期中：显示今天第几天；非经期：显示距上次天数、预测下次及倒计时 |
| `/生理期记录` | 显示最近6次历史记录、平均周期、平均经期天数、预测下次 |

## 自动提醒

通过定时任务（依赖 AstrBot 的 `future_task` 功能），每天莫斯科时间 10:00 自动检查：

- 预测日前 2 天 → 提醒"快来了，备好热水和退烧药"
- 经期中超过 10 天 → 提醒"时间有点长，注意身体"
- 都不触发则不发消息，不打扰

## 文件结构

```
astrbot_plugin_period_tracker/
├── main.py            # 插件主逻辑
├── metadata.yaml      # 插件元数据
├── period_data.json   # 数据存储（自动生成）
└── README.md
```

## 数据格式（period_data.json）

```json
{
  "records": [
    {
      "start": "2026-03-01",
      "end": "2026-03-06",
      "duration": 6,
      "cycle": 30
    }
  ],
  "current": null
}
```

- `records` — 已归档的历史记录数组
- `current` — 当前进行中的经期（null 表示不在经期）
- `start` — 开始日期
- `end` — 结束日期
- `duration` — 经期天数（start 到 end 的天数+1）
- `cycle` — 周期天数（上次 start 到本次 start 的间隔）

## 计算逻辑

1. 经期天数 = (结束日期 - 开始日期).days + 1
2. 周期天数 = (本次开始 - 上次开始).days
3. 平均周期 = 最近 3 次周期天数的平均值（不足 3 次按实际计算）
4. 预测下次 = 最近一次开始日期 + 平均周期天数
5. 周期合理范围：15-60 天（超出不计入平均）
6. 无历史数据时默认按 28 天周期预测

## 权限控制

插件内设置了 `TARGET_QQ`，只响应指定 QQ 号的消息，其他人发送相同命令不会触发任何回复。

修改方法：打开 `main.py`，找到 `TARGET_QQ = ""`，改成目标 QQ 号。

## 安装与部署

1. 将整个 `astrbot_plugin_period_tracker` 文件夹放入 `AstrBot/data/plugins/` 目录下
2. 确保 `metadata.yaml` 和 `main.py` 在插件根目录
3. 重启 AstrBot：`docker restart astrbot`
4. 测试：发送 `/来了` 确认插件响应

## 时区说明

所有日期基于莫斯科时间（UTC+3）。
代码中 `MSK = timezone(timedelta(hours=3))`，如需修改时区改这一行即可。

## 注意事项

1. `period_data.json` 是唯一的数据文件，建议定期备份
2. 手动编辑 JSON 时注意格式，否则插件会读取失败
3. 如果忘记说"走了"就说了下一次"来了"，上一次会缺少结束记录——目前需要手动补 JSON
4. 定时提醒依赖 AstrBot 的 `future_task` 功能，确保容器持续运行

---

**设计叶枔枖，编写沈砚清。** 🩸
