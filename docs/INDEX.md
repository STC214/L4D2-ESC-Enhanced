# 文档索引

当前汇总发布：**v1.15.9（一个根目录 EXE 便携 ZIP）**；C 配套 DLL **1.3.8**，独立喷漆选择器 UI **0.2.4／DLL 0.2.3**，Go/Win32 Spray Studio **1.12.3**。历史文档中的“当前/最新”只指其写作阶段。

- [便携整合包使用说明](便携整合包使用说明.md) — `Deploy.cmd` 一键安装 C＋原始数字喷漆，`Spray_Manager.cmd` 管理个人素材
- [v1.15.9 发布说明](releases/v1.15.9.md) — 右侧按钮组等分居中、随窗口调整并修复圆角残色
- [v1.15.8 发布说明](releases/v1.15.8.md) — 喷漆工作台布局、按钮分组和独立的可滚动操作状态
- [v1.15.7 发布说明](releases/v1.15.7.md) — 选择器正式文件名、旧名称迁移及琥珀色整套部署按钮
- [v1.15.6 发布说明](releases/v1.15.6.md) — 整套部署当前槽位、仅更新喷漆，以及便携版标题
- [v1.15.5 发布说明](releases/v1.15.5.md) — 17 项勾选框文字常亮，三项进图默认关闭
- [v1.15.4 发布说明](releases/v1.15.4.md) — 修复宽光圈手电掉光，默认光圈 114／射程 1350
- [v1.15.3 发布说明](releases/v1.15.3.md) — 手电默认 100，适配新版引擎，保留根目录 EXE 和备份回退

## 当前 C：安装与维护

| 文档 | 内容 |
|---|---|
| [C 使用说明](C使用说明.md) | 下载、依赖、成套安装、默认项、网络图、卸载及最近事务回退 |
| [勾选与提交](C勾选与提交.md) | 原生提交与延迟确认的机制历史；当前选项以 C 使用说明为准 |
| [开发与验证](开发与验证.md) | 构建条件、当前工具入口、审查证据、部署与发布注意事项 |
| [项目首页](../README.md) | 当前功能与快速安装入口 |
| [项目目录说明](项目目录说明.md) | 源码、构建入口、生成输出、历史归档与本地私有数据 |

## 当前独立喷漆工具：不是 C 自带功能

- [喷漆工具详细使用说明](喷漆工具使用说明.md) — 面向使用者：安装、界面、三种导入、动画最低帧数、画质、部署、备份与常见问题
- [喷漆导入工具文档入口](喷漆导入工具.md) — 保留旧链接，集中导航到当前教程、版本说明和历史归档
- [喷漆开发与历史记录（归档）](archive/spray_importer/开发与历史说明.md) — 历史实现、格式变更、构建和验证记录，不替代当前教程
- [独立喷漆选择器开发记录](喷漆选择器开发记录.md) — 进战役前选择已实测生效；局内即时更换未实现
- [v1.14.0 汇总发布](releases/v1.14.0.md) — 一键首次部署、游戏内 C／喷漆清理和可回退事务

## 平台研究：不是 C 自带功能

以下是对特定版本/检查时刻的记录，不是对当前工坊最新版或当前机器安装状态的持续保证。小地图/世界导航由相应平台提供，不由 C 提供。

- [平台来源、下载逻辑与功能冲突清单](平台来源与功能冲突清单.md)
- [Evolved 小地图位置与尺寸设置](L4D2Evolved_小地图位置与尺寸设置.md)
- [Evolved 适配流程与未来 EXE 规范](L4D2Evolved_自动适配流程与EXE实现规范.md) — 设计资料，EXE 尚未实现
- [Evolved 清理记录](Evolved清理记录.md) — 当次清理记录，不代表此后从未重新安装
- 机器可读资料：[平台元数据](workshop-platforms.json)、[适配规则 v1](evolved-adaptation-rules.v1.json)

## 版本发布记录

以对应标签的发布包为准，旧版本说明不替代当前教程；本机 `dist/` 与 `reports/` 是可再生成的工作目录，历史文件可能已清理。

- [v1.14.0：一键部署、游戏内项目清理与可恢复事务](releases/v1.14.0.md)
- [v1.13.0：游戏路径记忆、配置保护与目录整理](releases/v1.13.0.md)
- [v1.12.0：动画进度、最低帧数和单份备份](releases/v1.12.0.md)
- [v1.11.0：槽位编号命名与一键恢复默认](releases/v1.11.0.md)
- [v1.10.0：1024 母版与清晰度优先导入](releases/v1.10.0.md)
- [v1.9.2：流式载荷与诊断边界复核](releases/v1.9.2.md)
- [v1.9.1：大 APNG 流式导入与失败诊断](releases/v1.9.1.md)
- [v1.9.0：动画局部刷新、现代目录窗口与 APNG](releases/v1.9.0.md)
- [v1.8.0：正方形等比例动画预览与图片点击选择](releases/v1.8.0.md)
- [v1.7.1：GIF 逻辑背景与部署恢复校验](releases/v1.7.1.md)
- [v1.7.0：静态／动画预览与 GIF／VTF 动画支持](releases/v1.7.0.md)
- [v1.6.0：VPK 直接导入、动画全帧与生产部署保护](releases/v1.6.0.md)
- [v1.5.1：焦点、链接图标和成品替换保护](releases/v1.5.1.md)
- [v1.5.0：深色 Spray Studio 和内置图标](releases/v1.5.0.md)
- [v1.4.0：C、完整选择器、Go/Win32 工具与审查证据汇总](releases/v1.4.0.md)
- [v1.3.2：原生菜单置顶与光圈默认值 114](releases/v1.3.2.md)
- [v1.3.1：勾选提交与延迟确认](releases/v1.3.1.md)
- [v1.3.0：轮廓默认项与手电整合](releases/v1.3.0.md) — 勾选提交缺陷由 1.3.1 修复
- [v1.2.4：同图重载](releases/v1.2.4.md)
- [v1.2.3：进图光圈 165](releases/v1.2.3.md)
- [v1.2.0：天气/尸体默认项](releases/v1.2.0.md)

## 历史归档：用于追溯，不照抄安装

原文保留并增加归档标记，Markdown 内部链接已按新位置调整。代码块中的项目路径仍按项目根目录解释；研究数据和原始基线未随文档移动。

| 阶段 | 归档 |
|---|---|
| 旧首页、B 全屏菜单与累计阶段记录 | [历史 README](archive/README_B_TO_C_HISTORY.md)、[原始分析](archive/ANALYSIS.md) |
| LED、网络图与 HUD 初次整合 | [C 旧说明](archive/C_README.md)、[HUD](archive/C_HUD_INTEGRATION.md) |
| TUMTaRA 冲突与局部合并 | [冲突检查](archive/TUMTARA_CONFLICT.md)、[合并记录](archive/C_TUMTARA_INTEGRATION.md) |
| 会话默认项、首次 ESC 及审查演进 | [默认项](archive/C_SESSION_DEFAULTS.md)、[菜单合并](archive/C_MENU_CONSOLIDATION.md)、[专项审查](archive/C_SESSION_AUDIT.md)、[早期全量审核](archive/FULL_AUDIT_REPORT.md) |
| 已被替换的右下聊天布局 | [旧聊天布局](archive/C_CHAT_BOTTOM_RIGHT.md) |
| 临时恢复两档滑条 | [过渡修复与分组](archive/C开关修复与排列.md) |
| 独立手电测试，现已整合进 C | [末端淡出测试](archive/FLASHLIGHT_NOFADE_TEST.md)、[RGB 增益测试](archive/FLASHLIGHT_GAIN2X_TEST.md) |
| Evolved 1.2.5 初次研究/适配/部署 | [使用研究](archive/evolved/使用方法与研究记录.md)、[本机适配](archive/evolved/本机游戏适配方案.md)、[部署与地图入口](archive/evolved/部署结果与地图导航入口.md) |

## 文档管理约定

- `README.md` 只描述当前 C，不堆叠早期安装步骤。
- 所有业务 Markdown 放在 `docs/`；`docs/archive/` 是阶段材料，`docs/releases/` 是版本记录。
- `AGENTS.md` 保留根目录，作为生效的工作区规则；`reports/` 的自动生成报告不作为业务教程移动。
- 核心日志/审查报告通常不提交 Git；资料里列出的本地路径不意味着 GitHub 下载 ZIP 包含这些证据或基线。
