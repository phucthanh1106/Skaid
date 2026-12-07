import os
import requests
from app import config
from app.rag.bm25 import bm25_search

# app.config loads the existing backend .env file.
OLLAMA_URL = os.environ["OLLAMA_URL"].rstrip("/")
QDRANT_URL = os.environ["QDRANT_URL"].rstrip("/")
QDRANT_API_KEY = os.environ["QDRANT_API_KEY"]
COLLECTION = "qwen3_embedding_06b_pages"
EMBEDDING_MODEL = "qwen3-embedding:0.6b"

# Read the indexed pages for the keyword search. 
# (Read all records in the database and return a collection of {page_id: point} with point containing title, text, page number,...)
def load_keyword_pages(headers):
    pages = {}
    offset = None
    url = f"{QDRANT_URL}/collections/{COLLECTION}/points/scroll"

    # Keep reading until Qdrant has returned every page.
    while True:
        request = {"limit": 256, "with_payload": True, "with_vector": False}
        if offset is not None:
            request["offset"] = offset

        response = requests.post(url, headers=headers, json=request, timeout=60)
        response.raise_for_status()
        result = response.json()["result"]

        for point in result["points"]:
            pages[point["id"]] = point

        offset = result["next_page_offset"]
        if offset is None:
            return pages


# Combine the two rankings and return the best page IDs.
def fuse_rankings(vector_ids, keyword_ids, limit=3):
    scores = {}
    for ranking in (vector_ids, keyword_ids):
        for rank, page_id in enumerate(ranking, start=1):
            scores[page_id] = scores.get(page_id, 0) + 1 / (60 + rank)
    
    # Return the highest-scoring page IDs.
    return sorted(scores, key=scores.get, reverse=True)[:limit]


# Embed a question and retrieve the three closest slides.
def retrieve_pages(question, hybrid=True):
    embedding_request = {
        "model": EMBEDDING_MODEL,
        "input": question,
        "truncate": False,
        "keep_alive": "10m"
    }

    # Use the same embedding model used during ingestion.
    response = requests.post(f"{OLLAMA_URL}/api/embed", json=embedding_request, timeout=300)
    response.raise_for_status()
    vector = response.json()["embeddings"][0]

    # Search Qdrant and include the stored text and source metadata.
    search_request = {
        "query": vector,
        "limit": 10 if hybrid else 3,
        "with_payload": True
    }
    headers = {"api-key": QDRANT_API_KEY}
    url = f"{QDRANT_URL}/collections/{COLLECTION}/points/query"

    response = requests.post(url, headers=headers, json=search_request, timeout=60)
    response.raise_for_status()

     # Keep vector-only retrieval available for comparison.
    vector_results = response.json()["result"]["points"]
    if not hybrid:
        return vector_results

    # Search the titles and text of the indexed pages with BM25.
    pages = load_keyword_pages(headers)
    chunks = {}
    for page_id, point in pages.items(): # Turn pages into chunks
        payload = point["payload"]
        title = payload.get("page_title") or ""
        chunks[page_id] = f"{title}\n{payload['text']}"

    keyword_ids = bm25_search(question, chunks, limit=10)
    vector_ids = [point["id"] for point in vector_results]

    # Merge the rankings and return the payloads used by the prompt builder.
    ranked_ids = fuse_rankings(vector_ids, keyword_ids)
    for point in vector_results:
        pages[point["id"]] = point
    return [pages[page_id] for page_id in ranked_ids]
