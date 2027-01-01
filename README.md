# Quote Check · 多数据源行情校验工具

同一天，A 和 B 报收 42.50，C 报收 42.05。差异来自收盘价，还是同一天的整条行情都不同？展开日线明细，直接对照各来源的原始数值。

## 打开演示

在 GitHub 选择 **Code → Download ZIP**，解压后双击 **demo.html**。这份交互报告可以单独离线打开，无需登录或安装软件。项目附带的三个来源、12 个日期和 26 条报价均为虚构，不对应真实证券或市场日历。

- 选择「需复核」，打开 3 月 3 日，查看收盘价分歧。
- 选择「无法确认」，打开 3 月 10 日。开盘价、收盘价和成交量各自都有两家相同，但找不到两条完全相同的日线。
- 对比 3 月 11 日和 13 日。两天都没有报价，日历中前一天为应有报价的交易日，后一天为停牌日。

| 示例结果 | 天数 | 含义 |
| --- | ---: | --- |
| 一致 · ok | 3 | 全部来源各有一条有效日线，五项数值完全相同 |
| 需复核 · review | 4 | 超过半数来源的完整日线一致，其他来源有差异、缺报、重复或异常 |
| 无法确认 · blocked | 4 | 完整日线没有严格多数支持，或停牌日出现报价 |
| 停牌无报价 · halted | 1 | 日历标记为停牌，所有来源都没有报价 |

## 本地运行

使用 Python 3.9 或更高版本，无第三方依赖。进入解压后的项目文件夹运行以下命令。

```sh
python3 check.py
python3 check.py --html review.html
python3 check.py --json review.json
python3 -B -m unittest -v
```

第一条打印逐日结果，第二、三条分别新建离线报告和 JSON 明细。程序不覆盖已有文件。最后一条运行测试。打开生成的 HTML 时不用保留其他文件。仓库中的 `report.html` 是生成报告所用的模板。

## 检查自己的表格

一次只检查一个标的。先把来源的交易日期、时区、币种、复权口径和成交量单位统一，再按附带的两张 UTF-8 CSV 样表准备输入。日期使用 `YYYY-MM-DD`，列名和顺序与样表一致。

| 文件 | 需要的内容 |
| --- | --- |
| [sessions.csv](sessions.csv) | 每个预期日期一行。`open` 表示交易日，`halted` 表示停牌。请用独立日历，才能发现所有来源同时缺报的日期 |
| [quotes.csv](quotes.csv) | 日期、来源、开盘价、最高价、最低价、收盘价、成交量。四个价格均为正十进制数，开盘价和收盘价须位于高低价之间，成交量为非负整数 |

```sh
python3 check.py --sessions sessions.csv --quotes quotes.csv --sources A B C --html local.html
```

用自己的两个文件名替换样表文件名，`--sources` 后列出预期的全部独立来源，至少两个。可以只用来源代号。报告包含输入报价与来源名，请将私人文件和生成的报告留在本地。

### 如何判定

- 对同一天的整条日线比较五项十进制数值。`41.20` 与 `41.2` 相等。不会拼接字段、四舍五入后投票、插值或改写原表。
- 同一天同一来源有多条记录时，该来源当天全部排除。缺失或无效的来源仍计入预期总数。例如四个来源中两家相同、另两家缺失，仍为「无法确认」。
- 表头、日期或列数错误、日历重复、未知来源以及日历外报价会停止本次检查。有效输入中发现的行情问题逐日保留。程序运行成功只表示完成核对，自动化使用时请检查 JSON 中每个日期的 `status`。
- 工具只比较输入之间的一致性，无法识别多个来源共享的错误或自行验证停牌事件。请单独复核所用日历、来源独立性和数据口径。

## English

Compare complete daily OHLCV records from two or more sources against a separate session calendar. Open `demo.html` for a self-contained interactive example, or use `python3 check.py` to check local CSV files. All included data is synthetic. No network access or third-party dependencies are required.
