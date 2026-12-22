# 探针结果 · PROBE_RESULTS

> 日期：2026-12-22（立项审核通过当日）· 口径：实测 / 推测 / 未测 分开标。

## P0 平台探针（VM 跑国内版 Linux 客户端）——⏸ 已下载，未运行，待老大确认

实测：
- VM 环境：x86_64 Linux、Python 3.12.3、Node/Xvfb/git 齐全；内存 7.8GiB（可用约 1.6GiB，吃紧，与 PROBE_PLAN 预判一致）；磁盘充足。
- 官方 Linux 包存在且版本与老大 Windows 版一致：`lceda-pro-linux-x64-4.1.128.zip`（image.lceda.cn 官方文件域，313MB），已下载到 `tools/` 并解压，内含 `lceda-pro/lceda-pro` 可执行文件与官方 docs（cli-for-ai.md 等）。**版本号 4.1.128 ≥ 推荐门槛 4.1.118，A 线版本风险解除（实测包名，运行时版本未测）。**

卡点（未测原因）：
- 运行该客户端二进制前，VM 安全检查拦截了对该下载内容的执行，要求用户本人确认后才能继续。本阶段未运行 `lceda-pro --help/doctor/open`，未读包内 docs，未做激活。
- 需要老大一句话确认：「同意在 VM 运行嘉立创EDA Linux 客户端」。确认后下一阶段依次跑：`--help` → `doctor` → Xvfb headless `open` → invoke 版本探针 → 建空工程放焊盘 save → 系统库小查询。半天封顶，失败切 B 线（老大 Windows 跑采集脚本回传 JSON）。
- 激活说明（推测，待实测）：官方文档称首次安装需激活文件、下载页一键复制激活内容；半离线模式据教程称无需登录。若激活/登录卡住，记录事实，库查询挪老大机器，不索要账号密码。

## P1–P14 —— 未测

全部依赖 P0 客户端跑起来（或 B 线老大 Windows 执行）。探针清单与预期见 PROBE_PLAN.md §3，优先级 P0–P7 第一批。

## 本阶段已落地的离线部分（实测通过）

- `boardgate/` Python 骨架：core 数据结构、值/封装归一化、丝印检查（字号离群/隐藏/文字互压）、BOM L1 自相矛盾、Markdown 报告、CLI、AI 厂商接口层（OpenAI/Gemini/DeepSeek，无 key）。
- 合成测试板夹具 5 项单元测试全过；CLI 对合成板出报告：必须改 1（C1 改值不改编号）、建议改 2（R1 字号离群、板名与 REV A 互压），正常料不误报。
- 推测项已标注：文字占位字宽系数 0.6、锚点左下角、FontSize 单位 mil——均待 P3 探针标定。
