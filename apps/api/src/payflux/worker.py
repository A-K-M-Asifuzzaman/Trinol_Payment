"""Run the outbox and email consumers together for the free showcase."""

import asyncio

from payflux.email_worker import main as email_main
from payflux.outbox_worker import main as outbox_main


async def main() -> None:
    await asyncio.gather(outbox_main(), email_main())


if __name__ == "__main__":
    asyncio.run(main())
