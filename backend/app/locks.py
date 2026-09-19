"""One API process / worker for MVP; serialize async FHIR work per encounter."""

import asyncio
from collections import defaultdict

encounter_locks = defaultdict(asyncio.Lock)
