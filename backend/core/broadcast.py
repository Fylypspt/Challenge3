import asyncio

# One queue per open dashboard
listeners: set[asyncio.Queue] = set()


def send_to_dashboards(item) -> None:
    for queue in listeners:
        try:
            queue.put_nowait(item)
        except asyncio.QueueFull:
            pass  # this dashboard is too slow, it skips one update
