# MLLPBench 医院 HL7/MLLP 接口机母仓

**所属领域**：系统与存储 · 畸形字节流对抗编解码  
**场景**：住院系统集成 · HL7 v2 文本经 MLLP 帧界（`0x0B` … `0x1C 0x0D`）进出；消息**落地册**与**拒收廊**分轨。

与 `50-walseg`（WAL 页式段卷）、`pulsegrid` / `ribwave` / `drumcan` 线**架构正交**：本仓不使用 WAL 页或槽本，切口通过 **段型目录**（`seg_catalog/segments/<段型>/`）发现登记。

## 一键起栈

```bash
docker compose up -d --build
```

浏览器打开：`http://127.0.0.1:15427/`  
默认值班账号：`mllp01` / `mllp01`

## 本地开发（秒级 pytest）

```powershell
cd projects/51-mllpbench
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
$env:PYTHONPATH="backend"
$env:MLLPBENCH_DB="data/mllpbench.sqlite"
$env:MLLPBENCH_FIXTURES="fixtures"
uvicorn mllpbench.app:app --host 127.0.0.1 --port 15426
```

另开终端：

```powershell
pytest -q
python scripts/count_loc.py
```

## 目录要点

| 路径 | 说明 |
| --- | --- |
| `backend/mllpbench/framing/` | MLLP 编解码与字节流扫描 |
| `backend/mllpbench/hl7/` | 段扫描、转义、校验 |
| `backend/mllpbench/router/` | 院内路由档案与环检测 |
| `backend/mllpbench/ledger/` | 落地册 / 拒收廊 / 归档读 |
| `backend/mllpbench/seg_catalog/` | **段型目录**切口登记（15 空桩） |
| `static/` | Vue3 控制台：入站大厅、落地册、拒收廊、段型目录 |
| `fixtures/` | 患者名册、归档 HL7 样本 |

## 环境变量

- `MLLPBENCH_DB`：SQLite 路径（默认 `data/mllpbench.sqlite`）
- `MLLPBENCH_FIXTURES`：种子目录（默认 `fixtures`）

## 双结束块粘连残尾（口径乙 · 已接线）

院内口径锁定为**乙 · 残尾隔离进拒收廊**，一经选定不得改口：

- 同一粘连流中，帧界定完整且译码通过的合规帧照常进入**正式落地册**；
- 被 `0x1C 0x0D` 双结束块撕出的半截残尾帧单独抽入**拒收廊**留证计数
  （`reason=double_eb_residual`），永不写正式行；
- 双册边界分明，正式落地册残尾行恒为 0。
- 段型目录 `FRAME/mllp_double_eb` 的帧界结论与落地册、拒收廊同源，
  检出异常显示“残尾已隔离 / 检出双结束块粘连”，不显示“帧界齐套完整”。

复现样本：`fixtures/bytes/ML-DEB-02.b64`（单次缓冲内两枚结束块 + 半截残尾）。
入站大厅“注入 MLLP 字节样本”或 `POST /api/ingest/sample_mllp` 可一键复现。

帧尾切分器 `framing/glue.py` 为增量式、内存有界（与流长度无关），
高频粘连残流风暴下峰值内存增量 < 64 MiB。

## 切口空桩（段型目录）

共 15 个 slug，见 `ops/plans/50-52_系统存储_畸形字节流_三仓切口规划.md` 中 `51-mllpbench` 表；`wired()` 均为 `false`，供后续功能题埋雷。