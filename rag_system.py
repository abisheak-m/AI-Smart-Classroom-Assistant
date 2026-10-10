import re

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


# =========================================================
# SPLIT NOTES INTO CHUNKS
# =========================================================

def split_text(text, chunk_size=1000):

    if not text:
        return []

    # Keep useful spacing and clean excessive blank lines
    text = re.sub(r'\r\n?', '\n', text)
    text = re.sub(r'\n{3,}', '\n\n', text)
    text = text.strip()

    if not text:
        return []

    chunks = []

    # First split by paragraphs
    paragraphs = re.split(r'\n\s*\n', text)

    current_chunk = ""

    for paragraph in paragraphs:

        paragraph = paragraph.strip()

        if not paragraph:
            continue

        # If adding paragraph stays within limit
        if len(current_chunk) + len(paragraph) <= chunk_size:

            if current_chunk:
                current_chunk += "\n\n"

            current_chunk += paragraph

        else:

            if current_chunk:
                chunks.append(current_chunk)

            # Very large paragraph
            if len(paragraph) > chunk_size:

                for i in range(
                    0,
                    len(paragraph),
                    chunk_size
                ):

                    chunks.append(
                        paragraph[i:i + chunk_size]
                    )

                current_chunk = ""

            else:

                current_chunk = paragraph

    if current_chunk:
        chunks.append(current_chunk)

    return chunks


# =========================================================
# RETRIEVE RELEVANT CHUNKS
# =========================================================

def retrieve_relevant_chunks(
    question,
    chunks,
    top_k=3
):

    if not question or not chunks:
        return []

    # Remove empty chunks
    chunks = [
        chunk.strip()
        for chunk in chunks
        if chunk and chunk.strip()
    ]

    if not chunks:
        return []

    question = question.strip()

    # =====================================================
    # TF-IDF
    # =====================================================

    documents = chunks + [question]

    vectorizer = TfidfVectorizer(
        stop_words="english",
        lowercase=True,
        ngram_range=(1, 2),
        sublinear_tf=True
    )

    try:

        vectors = vectorizer.fit_transform(documents)

    except ValueError:

        return []

    question_vector = vectors[-1]

    chunk_vectors = vectors[:-1]

    similarities = cosine_similarity(
        question_vector,
        chunk_vectors
    )[0]

    ranked_indexes = similarities.argsort()[::-1]

    relevant_chunks = []

    # =====================================================
    # COLLECT RELEVANT RESULTS
    # =====================================================

    for index in ranked_indexes:

        score = float(similarities[index])

        # Only reasonably relevant chunks
        if score >= 0.01:

            relevant_chunks.append({

                "text": chunks[index],

                "score": round(
                    score,
                    3
                )

            })

        if len(relevant_chunks) >= top_k:
            break

    return relevant_chunks