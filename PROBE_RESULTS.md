# 探针结果 · PROBE_RESULTS

> 日期：2026-12-22（立项通过当日，老大已确认同意 VM 运行客户端）· 口径：实测 / 推测 / 未测。
> 原始 JSON 在 `probe-results/`。客户端 JLCEDA Pro 4.1.128.eafc08c8，半离线模式，未登录账号。

## 结论先行：A 线成立 ✅

VM 可全闭环：Xvfb + 持久编辑器服务 + CLI invoke 建工程/建板/放器件/查库/写回/保存/重开全部实测通过。老大 Windows 只做里程碑验收。B 线采集脚本形态保留为交付形态参考，不再是开发瓶颈。

运行要点（实测）：
- root 运行需 `ELECTRON_DISABLE_SANDBOX=1`；`chrome_crashpad_handler` 解压后无执行权限，须 `chmod +x`（否则服务 spawn 超时 SPAWN_OWNER_TIMEOUT）。
- 编辑器服务须常驻（持久 Xvfb :99 + 后台启动客户端），CLI 每条命令连 bridge；只靠单次 xvfb-run 时会话随进程退出而失效。
- 包装脚本：`tools/lceda-server.sh`（起服务）、`tools/lceda.sh`（CLI）。doctor 实测 connected:true, bridgeVersion 4.1.128, versionMatch:true。
- 内存：服务常驻后 available 约 0.96GiB，吃紧但可跑；大板性能 P12 待测。
- 数据目录 `~/LCEDA-Pro/`（config.json 半离线 HALF_OFFLINE，工程在 projects/）。

## 逐项结果

### P0 平台 ✅ 实测通过
--help / doctor / open --headless / invoke 版本探针（isClient:true, version 4.1.128）/ 建工程（eprj3）/ 建 Board（含原理图+PCB）/ 打开 PCB 文档 / 系统库查询，全部成功。无需登录、无需激活文件（半离线）。

### P1 接口对表 ✅ 大部实测
- `Object.keys(eda)` 存档（probe-results/p0-invoke.json）：dmt_*/lib_*/pcb_*/sch_* 实例名与推定一致，另有 pcb_Dfm、pcb_SourcePrimitiveComponent 等。
- doc api 逐类存档：DMT_Project/Board/Pcb、PCB_PrimitiveComponent(10方法)/Attribute/String/Pad/Primitive、LIB_Device(9)/Footprint(13)、PCB_Layer(15，含 getStackup)、PCB_Drc(44)、PCB_Net(16)、IPCB_Stackup、EPCB_LayerId。
- `--search impedance` 结果 0：无官方阻抗计算 API（与方案预判一致，阻抗表走公式估算+标注）。
- 入口链实测：createProject → openProject → waitForReady → createBoard → getAllPcbsInfo 拿 PCB uuid → openDocument + waitForDocumentReady。注意：工程未打开时 createBoard 静默返回空，必须先 openProject。

### P2 采集冒烟 ✅ 实测（小板）
放 AMS1117（系统库器件）成功，位号自动 U1。器件 getter 全集确认；getState_Footprint() 返回 {libraryUuid, uuid, name}（注意 uuid 是器件 uuid 形态，喂 getGeometry 前需核对——本次 getGeometry 用的是 footprintUuid 成功）。
属性图元 getAll() 不传 parent 返回全板属性 ✅；位号 Key="Designator"，另有 Footprint/Device 属性，layer=3，FontSize 默认 45（mil），LineWidth 6，alignMode=3。
getAllPropertyNames() 返回 OtherProperty 键集。

### P3 丝印语义 ✅ 部分实测
- FontSize 单位 mil（默认 45）；自由文本 create(3,x,y,text,'default',60,8,alignMode=3,...) 成功，alignMode 必须传 3（左下对齐，传 0 报错）。
- 文字 BBox 精确贴合：'+ PROBE' 字号60 → BBox 宽 268.2、高 60，锚点左下（minX=x, minY=y）。字宽系数：268.2/(60×7字符)=0.638，含空格；骨架假设 0.6 接近，待多样本标定。
- 旋转 90° BBox 为轴对齐包络 ✅（'ROT90' 45号 → 宽45、高140，minX=x-45）。
- 未测：底层镜像、中文/Ω 字符（'+ PROBE Ω' 首次因 alignMode 错误未建成，Ω 待单独验）。

### P4 本体占位 ✅ 实测
- 器件 BBox 含位号 ✅（minX 与位号 x 一致）——不能直接当本体盒。
- LIB_Footprint.getGeometry(footprintUuid, libraryUuid) 返回 bodyBBox / fullBBox / pads[]（含每焊盘 bbox/形状/层）✅，坐标为封装原点相对系。丝印压本体判定用 bodyBBox + 器件坐标/旋转变换。
- 未测：自制封装无 3D 时 bodyBBox 可信度、底层镜像变换。

### P5 回写持久性 ✅ 实测通过（关键）
attribute.modify(id,{fontSize:30}) 部分更新成功，读回 30；string.create 加文本成功；save 后关会话 --destroy、重开工程，字号 30 与两条文本都在 ✅。社区「重启回滚」警告在本版本/此路径未复现。
未测：锁定图元 modify、命令组撤销、importChanges 冲刷。

### P6 属性全集 ⚠️ 部分实测
- PCB 侧器件 OtherProperty 不含 Value/Supplier Part（AMS1117 通用器件只有 Footprint/3D/Supplier Footprint 等）；Name 是模板串 `={Manufacturer Part}` ✅（解析须防模板）。
- 库器件 otherProperty 齐全：Value/Tolerance/Voltage Rated/Supplier Part/Manufacturer Part/JLCPCB Part Class/Datasheet 等 ✅（C19702 样本）。
- 未测：带 C 编号器件放置后 PCB 侧 SupplierId/Value 是否齐全、原理图侧对照、改值不改编号三处一致性——P0 物料 L1 的原料通道下一步优先验。

### P7 LIB_Device ✅ 实测（重要限制一条）
- search 免登录可用（半离线，系统库）✅；getByLcscIds('C19702') 返回完整器件（值/封装 C0603/耐压 10V/描述）✅，L1 通道成立。
- **batchSearchDevices 离线不可用** ❌ 实测报错 "unavailable in client offline mode; use search per keyword instead"。L2 查无组合只能用 search/searchByProperties 逐词查（或在线模式，老大机器）。searchByProperties 未测。
- 封装名双形态实测：footprintName="C0603"，Supplier Footprint="0603"——别名表必须处理。

### P10 叠层 ✅ 实测
getStackup() 无需预设即返回默认两层叠层：层序/铜厚 1.38mil/FR4 介质 59.45mil/介电常数 4.5/总厚 62.99mil，unit=mil ✅。阻抗表原料成立。

### P8/P9/P11–P14 未测
P8 官方器件标准化 UI 行为（要老大截图）；P9 封装内嵌图元/getDocumentSource；P11 板框/孔/Mark/DNP；P12 大板性能；P13 .epcb2 离线解析（文件已生成在 ~/LCEDA-Pro/projects/BoardGate Probe/pcb/PCB1.epcb2，可随时离线验）；P14 模型通道。

## 对 P0 功能的影响
- 丝印医生：采集（属性+自由文本+BBox+bodyBBox）与回写（modify/create/save/持久化）全通，骨架的 0.6 字宽系数可由 BBox 实测标定（首样本 0.638）。可直接进入真板数据联调。
- 物料 L1：getByLcscIds 通道成立且字段齐；待验「带编号器件放上板后 PCB 侧读法」与改值场景。L2 受 batchSearch 离线限制，改走 search 逐词+本地精确过滤，限频待测。
- 架构定版：A 线，宿主 Python + invoke JS 代码文件；客户端版本锁定 4.1.128（两边一致）。

### P15 网络/走线/差分对采集 ✅ 实测（2026-12-24，阻抗模块）
新建探针工程「BoardGate 阻抗探针」（空 PCB 起步）实测：
- `pcb_Net.getAllNetsName()` / `getAllNets()`：空板返回 []；画走线后返回全部网络，`getAllNets` 每项 {net, color, length(mil)} ✅
- `pcb_PrimitiveLine.create(net, layer, startX, startY, endX, endY, lineWidth)` 成功建走线（USB_DP/DM、ETH_TXP/TXN、RF_ANT、RESET_N、CLK_25M 共 7 条，线宽 6/8/12mil，顶层 layer=1）；`getAll()` 读回 getState_Net/Layer/LineWidth/StartX/Y/EndX/Y 与写入一致 ✅。走线间距无现成字段，由线段几何算（边到边=中心距−两线宽均值）。
- `pcb_Drc.createDifferentialPair(name, positiveNet, negativeNet)` 返回 true；`getAllDifferentialPairs()` 返回 [{name, positiveNet, negativeNet}] ✅（ETH_TX 实测）。`getAllNetClasses()` 空板返回 []。
- `pcb_Drc.getNetRules()` 可读：每网络一条，Safe Spacing/Track 等多为 "default"，差分对成员多 "Differential Pair": "default" 字段——规则值未设定时读不到具体线宽线距，阻抗表只报实际走线值。
- `getStackup()` 复测与 P10 一致：默认两层、铜厚 1.379mil、FR4 59.45mil/εr4.5、总厚 62.99mil，layers[] 带 kind(copper/dielectric/other)/thickness/permittivity ✅。当前规则配置名 "JLCPCB Capability(Two Layers Board)"。
- 未测：弧线走线（pcb_PrimitiveArc，探针板为 0 条）、内层走线层号、多层板叠层解析、已设定差分规则时 getNetRules 的具体数值形态。

### P16 L2 查库 search 通道 ✅ 实测（2026-12-24，BOM L2）
- `lib_Device.search(keyword, undefined, undefined, undefined, limit, 1)` 免登录可用，返回项含 name/supplierId/footprintName/description/classification（如 ["电容","钽电容"]），otherProperty 带 Value / Supplier Footprint（如 CASE-B_3528）/ Voltage Rated——类别+值+封装本地精确过滤原料齐。
- 冷启动库未初始化时抛错「库列表尚未初始化完成」，约数秒后恢复；该词按查不了处理、不下结论。
- 实测：搜 100uF 前 50 条同值器件封装为钽壳号/电解，无 0603 MLCC；10uF/0603、100nF/0603、100uF/CASE-B 均精确命中。L2 只取前 50 条，冷门组合可能漏查到，报告措辞为「未查到」。
