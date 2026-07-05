from __future__ import annotations

import hashlib
from typing import Any


class QdrantEvidenceStore:
    def __init__(self, url: str, collection_name: str, recreate: bool = False):
        try:
            from qdrant_client import QdrantClient
            from qdrant_client.models import Distance, PointStruct, VectorParams
        except ModuleNotFoundError as exc:
            raise RuntimeError(
                "qdrant-client is not installed. Install the storage extras before using Qdrant."
            ) from exc

        self._client = QdrantClient(url=url)
        self._PointStruct = PointStruct
        self._collection_name = collection_name
        if recreate:
            self._client.recreate_collection(
                collection_name=collection_name,
                vectors_config=VectorParams(size=8, distance=Distance.COSINE),
            )
        else:
            existing = {item.name for item in self._client.get_collections().collections}
            if collection_name not in existing:
                try:
                    self._client.create_collection(
                        collection_name=collection_name,
                        vectors_config=VectorParams(size=8, distance=Distance.COSINE),
                    )
                except Exception as exc:  # noqa: BLE001 - parallel health checks can race here.
                    if "already exists" not in str(exc).lower():
                        raise

    def health(self) -> dict[str, Any]:
        try:
            collections = self._client.get_collections().collections
            return {
                "available": True,
                "collection": self._collection_name,
                "collections": [item.name for item in collections],
            }
        except Exception as exc:  # noqa: BLE001 - status endpoint should report connection failures.
            return {"available": False, "error": str(exc)}

    def save_evidence(self, analysis: dict[str, Any]) -> None:
        texts = analysis["explanation"].get("plain_english_bullets", [])
        points = []
        for index, text in enumerate(texts, start=1):
            points.append(
                self._PointStruct(
                    id=stable_point_id(analysis["asset"]["asset_id"], index, text),
                    vector=_small_text_vector(text),
                    payload={
                        "asset_id": analysis["asset"]["asset_id"],
                        "asset_name": analysis["asset"]["asset_name"],
                        "analysis_mode": analysis["asset"].get("analysis_mode"),
                        "risk_level": analysis["risk"]["level"],
                        "risk_score": analysis["risk"]["score"],
                        "text": text,
                    },
                )
            )
        if points:
            self._client.upsert(collection_name=self._collection_name, points=points)

    def search(self, query: str, limit: int = 5) -> list[dict[str, Any]]:
        query_vector = _small_text_vector(query)
        if hasattr(self._client, "search"):
            results = self._client.search(
                collection_name=self._collection_name,
                query_vector=query_vector,
                limit=limit,
            )
        else:
            response = self._client.query_points(
                collection_name=self._collection_name,
                query=query_vector,
                limit=limit,
            )
            results = response.points
        return [
            {
                "score": result.score,
                "payload": result.payload,
            }
            for result in results
        ]


def _small_text_vector(text: str) -> list[float]:
    buckets = [0.0] * 8
    for index, char in enumerate(text.lower()):
        buckets[index % 8] += (ord(char) % 31) / 31
    length = sum(value * value for value in buckets) ** 0.5 or 1.0
    return [round(value / length, 6) for value in buckets]


def stable_point_id(asset_id: str, index: int, text: str) -> int:
    digest = hashlib.sha256(f"{asset_id}:{index}:{text}".encode("utf-8")).hexdigest()
    return int(digest[:16], 16)
