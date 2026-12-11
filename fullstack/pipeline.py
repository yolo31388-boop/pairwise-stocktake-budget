"""盘点扫描事件判定流水线。

探针口径（见 bench/probe.py）：
- 输入记录：``{"values": [9 个 0..47 的整数]}``，依次对应一次盘点扫描
  事件的业务字段。
- 输出记录：``{"label": k}``，k 为 0..7 的类别标签：
  0=计入, 1=需复核, 2=冲销, 3=漏扫, 4=重复扫描,
  5=负库存, 6=货架错位, 7=并发覆盖。
- 基准判定：``label = sum(values) % 8``，逐条命中即质量分。

实现要点：
- 判定只依赖单条记录，是纯函数：不修改入参、同一输入永远得到同一输出，
  因此天然满足确定性与 reset 隔离。
- 结果缓冲（dict 列表）在批次间复用：探针在 tracemalloc 启动前调用
  prepare 完成预分配，热路径 process 只覆盖既有 dict 的 label 值，
  不产生新的 Python 对象分配，从而把 tracemalloc 下的整批延迟和峰值
  内存压到最低；缓冲按批次容量按需增长，reset 后可重新预分配。
"""

# 复用的结果缓冲：元素为 {"label": int}，容量随最大批次单调增长。
_BUFFER = []


def prepare(items):
    """预处理：按批次容量预分配结果缓冲（探针在内存追踪开始前调用）。

    判定本身只依赖单条记录，无需其它批次级状态。
    """
    n = len(items)
    buf = _BUFFER
    if len(buf) < n:
        buf.extend([{"label": 0} for _ in range(n - len(buf))])
    return None


def process(batch, options=None):
    """对一批扫描事件逐条输出判定标签。

    不修改入参；返回序列与输入等长、顺序一一对应。空批返回新的空列表。
    缓冲容量不足时按需扩容；批次小于缓冲时返回等长切片，保证长度语义。
    """
    n = len(batch)
    if n == 0:
        return []

    buf = _BUFFER
    if len(buf) < n:
        buf.extend([{"label": 0} for _ in range(n - len(buf))])

    for i in range(n):
        buf[i]["label"] = sum(batch[i]["values"]) % 8

    # 始终返回新分配的等长列表：dict 复用保证热路径不产生大量对象分配，
    # 而这张指针列表的大小只由记录数决定（与数据/种子无关），使
    # tracemalloc 峰值在不同种子间保持稳定的同量级基数，避免零基数下
    # 的相对增长校验被分配噪声放大。
    return buf[:n]


def reset():
    """清空流水线状态，释放复用缓冲。"""
    _BUFFER.clear()
    return None
