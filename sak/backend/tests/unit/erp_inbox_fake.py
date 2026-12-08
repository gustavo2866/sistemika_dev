"""Doble GCS con generaciones, reemplazo y descargas condicionadas."""
from datetime import datetime, timezone
from pathlib import Path

from google.api_core.exceptions import NotFound, PreconditionFailed


class FakeBucket:
    name = 'test-erp'

    def __init__(self):
        self.objects = {}
        self.reads = []
        self.counter = 0

    def blob(self, name):
        return FakeBlob(self, name)


class FakeBlob:
    def __init__(self, bucket, name):
        self.bucket, self.name = bucket, name
        self.metadata = None

    def reload(self):
        if self.name not in self.bucket.objects:
            raise NotFound(self.name)
        value = self.bucket.objects[self.name]
        self.metadata = value['metadata']
        self.generation = value['generation']
        self.size = len(value['content'])
        self.updated = value['updated']

    def upload_from_string(self, content, **kwargs):
        self.bucket.counter += 1
        self.bucket.objects[self.name] = {
            'content': content, 'metadata': self.metadata,
            'generation': self.bucket.counter, 'updated': datetime.now(timezone.utc),
        }
        self.reload()

    def download_as_bytes(self, *, if_generation_match):
        self.reload()
        if self.generation != if_generation_match:
            raise PreconditionFailed(self.name)
        self.bucket.reads.append(self.name)
        return self.bucket.objects[self.name]['content']

    def download_to_filename(self, path, **kwargs):
        Path(path).write_bytes(self.download_as_bytes(**kwargs))
