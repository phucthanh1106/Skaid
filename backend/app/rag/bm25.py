import re
from collections import Counter
from math import log1p


# Find pages that match the query terms and rank them with BM25.
def bm25_search(query, chunks, limit=10):
    # Split the query into words and count word occurrences on each page.
    query_words = set(re.findall(r"\w+", query.lower()))
    term_counts = {}
    for page_id, text in chunks.items():
        term_counts[page_id] = Counter(re.findall(r"\w+", text.lower()))

    # Calculate each page's length and the average length across all pages.
    lengths = {page_id: sum(counts.values()) for page_id, counts in term_counts.items()}
    total_words = sum(lengths.values())
    return rank_bm25(query_words, term_counts, lengths, len(chunks), total_words, limit)


# Rank pages using term counts and statistics from the indexed corpus.
def rank_bm25(query_words, term_counts, lengths, total_chunks, total_words, limit=10):
    if not total_words:
        return []

    average_length = total_words / total_chunks

    # Calculate IDF once for each query term.
    idf = {}
    for word in query_words:
        df = sum(word in counts for counts in term_counts.values())
        idf[word] = log1p((total_chunks - df + 0.5) / (df + 0.5))

    # Score each page using IDF, term frequency, and page length.
    scores = {}
    for page_id, counts in term_counts.items():
        length_factor = 0.25 + 0.75 * lengths[page_id] / average_length
        score = 0
        for word in query_words:
            tf = counts[word]
            score += idf[word] * (tf * 2.2) / (tf + 1.2 * length_factor)

        if score > 0:
            scores[page_id] = score

    # Return the highest-scoring page IDs for RRF.
    return sorted(scores, key=scores.get, reverse=True)[:limit]


# Run the sample only when this module is executed directly.
if __name__ == "__main__":
    chunks = {3: "team roles roles roles", 6: "team roles", 20: "team"}
    print(bm25_search("what are the team roles", chunks))  # [3, 6, 20]