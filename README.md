# twmahjong

台灣十六張麻將的 Python 引擎。它負責局面、合法動作、算台、結算和牌譜驗證，
並提供介面讓真人、規則策略或模型控制四個座位。需要 Python 3.13 以上。

## 快速開始

在本 repo 開發時，用 `uv sync --locked` 安裝，再用 `uv run python` 開啟 Python：

```python
from twmahjong import Game, Taiwanese16

game = Game.create(Taiwanese16(), seed=42)
game.start()

seat = game.current_player()
print(game.legal_actions(seat))
```

`Taiwanese16` 使用 `tw16-mm-2025@2` 規則。舊 Python 程式可繼續使用
`TW16MM2025` 這個類別名稱。

## 套件目錄

| 路徑 | 功能 |
| --- | --- |
| `core/`、`rulesets/` | 遊戲狀態、合法動作、台灣十六張規則與結算 |
| `arena/`、`agents/` | 玩家座位介面、對局執行、內建策略與模型玩家 |
| `observation/`、`protocol/` | 座位視角、牌譜格式與重建 |
| `algorithms/`、`validation/` | 手牌評估、狀態檢查與模擬 |
| `adapters/` | 選裝的 Gymnasium、PettingZoo 和 OpenSpiel 整合 |

批次評測、瀏覽器牌桌和回放放在獨立的 `twmahjong-lab` 專案。
引擎的詳細規格見 [規格索引](documents/specs/README.md)。

## 驗證與打包

```sh
uv run --locked pytest
uv run --locked ruff check .
uv run --locked ruff format --check .
uv build
```

需要跑選裝環境的測試時，使用 `uv run --locked --all-extras pytest`。
