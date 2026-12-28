from pathlib import Path
from datetime import datetime, timezone
import json
import re
import time

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

ROOT = Path(__file__).resolve().parents[2]
KB = ROOT / "docs" / "knowledge_base"
REPORTS = ROOT / "reports" / "ai"

REPORTS.mkdir(parents=True, exist_ok=True)


class KnowledgeRetriever:

    def __init__(self):

        manifest = json.loads(
            (KB / "manifest.json").read_text(
                encoding="utf-8"
            )
        )

        self.chunks = []

        for document in manifest:

            content = (
                KB / document["file"]
            ).read_text(encoding="utf-8")

            paragraphs = re.split(
                r"\n\s*\n",
                content.strip()
            )

            index = 0

            for paragraph in paragraphs:

                paragraph = paragraph.strip()

                if not paragraph:
                    continue

                if paragraph.startswith("#"):
                    continue

                index += 1

                self.chunks.append({
                    "chunk_id": (
                        f"{document['id']}_{index}"
                    ),
                    "document_id": document["id"],
                    "title": document["title"],
                    "source": document["file"],
                    "text": paragraph
                })

        if not self.chunks:
            raise RuntimeError("Empty knowledge base.")

        self.vectorizer = TfidfVectorizer(
            lowercase=True,
            stop_words="english",
            ngram_range=(1, 2),
            sublinear_tf=True
        )

        corpus = [
            chunk["title"] + "\n" + chunk["text"]
            for chunk in self.chunks
        ]

        self.matrix = self.vectorizer.fit_transform(
            corpus
        )

    def retrieve(
        self,
        question,
        top_k=5,
        min_score=0.05
    ):

        if not isinstance(question, str):
            raise TypeError("Question must be text.")

        question = question.strip()

        if not question:
            return []

        if len(question) > 4000:
            raise ValueError("Question is too long.")

        top_k = max(1, min(int(top_k), 10))

        query_vector = self.vectorizer.transform(
            [question]
        )

        scores = cosine_similarity(
            query_vector,
            self.matrix
        ).ravel()

        ranked = scores.argsort()[::-1]

        results = []

        for index in ranked:

            score = float(scores[index])

            if score <= 0 or score < min_score:
                continue

            result = {
                **self.chunks[int(index)],
                "score": round(score, 6)
            }

            results.append(result)

            if len(results) >= top_k:
                break

        return results

    def build_context(self, question, top_k=5):

        results = self.retrieve(
            question,
            top_k=top_k
        )

        context = "\n\n".join(
            f"[{item['chunk_id']}]\n"
            f"Source: {item['source']}\n"
            f"{item['text']}"
            for item in results
        )

        return {
            "context": context,
            "sources": results
        }


def evaluate_retrieval():

    start = time.perf_counter()

    retriever = KnowledgeRetriever()

    cases = [
        (
            "What is delivered GMV and does it include freight?",
            "financial_metrics"
        ),
        (
            "Can we calculate net profit?",
            "financial_metrics"
        ),
        (
            "How do you calculate cancellation rate?",
            "order_metrics"
        ),
        (
            "What does RFM mean?",
            "customer_metrics"
        ),
        (
            "How is repeat customer rate calculated?",
            "customer_metrics"
        ),
        (
            "What is seller concentration?",
            "product_seller_metrics"
        ),
        (
            "How is on-time delivery defined?",
            "logistics_metrics"
        ),
        (
            "How are review sentiment labels calculated?",
            "review_metrics"
        ),
        (
            "How many geolocation duplicates were removed?",
            "data_quality"
        ),
        (
            "Did Holt damped outperform the naive forecast?",
            "forecasting"
        ),
        (
            "What rolling Z-score threshold is used?",
            "anomaly_detection"
        ),
        (
            "What is the Random Forest test precision?",
            "delivery_risk"
        ),
        (
            "Can the assistant access the silver schema?",
            "security_rules"
        )
    ]

    results = []

    print("\n=== RAG RETRIEVAL EVALUATION ===")
    print(f"Indexed chunks: {len(retriever.chunks)}")
    print(
        "Vocabulary size: "
        f"{len(retriever.vectorizer.vocabulary_)}"
    )

    for question, expected in cases:

        retrieved = retriever.retrieve(
            question,
            top_k=5
        )

        ids = [
            item["document_id"]
            for item in retrieved
        ]

        rank = (
            ids.index(expected) + 1
            if expected in ids
            else None
        )

        result = {
            "question": question,
            "expected_document": expected,
            "retrieved_documents": ids,
            "top_1_hit": rank == 1,
            "top_5_hit": rank is not None,
            "reciprocal_rank": (
                1 / rank if rank else 0
            )
        }

        results.append(result)

        status = (
            "PASS" if rank else "MISS"
        )

        print(
            f"[{status}] {question} "
            f"| expected rank: {rank}"
        )

    unknown_question = "zxqv blorf snargle"

    unknown_results = retriever.retrieve(
        unknown_question
    )

    unknown_pass = len(unknown_results) == 0

    print(
        "\nUnknown vocabulary handling: "
        + ("PASS" if unknown_pass else "FAIL")
    )

    metadata = {
        "executed_at": datetime.now(
            timezone.utc
        ).isoformat(),
        "retrieval_method": "TF-IDF cosine similarity",
        "document_count": len({
            c["document_id"]
            for c in retriever.chunks
        }),
        "chunk_count": len(retriever.chunks),
        "vocabulary_size": len(
            retriever.vectorizer.vocabulary_
        ),
        "evaluation_questions": len(results),
        "top_1_hit_rate": sum(
            r["top_1_hit"] for r in results
        ) / len(results),
        "top_5_hit_rate": sum(
            r["top_5_hit"] for r in results
        ) / len(results),
        "mean_reciprocal_rank": sum(
            r["reciprocal_rank"] for r in results
        ) / len(results),
        "unknown_vocabulary_test_passed": unknown_pass,
        "limitations": [
            "Lexical retrieval, not semantic embeddings",
            "Small manually authored knowledge base",
            "Evaluation questions are developer-authored",
            "Retrieval scores are not answer accuracy",
            "Unknown vocabulary test does not establish general out-of-domain detection",
            "End-to-end LLM answer evaluation is pending"
        ],
        "execution_seconds": round(
            time.perf_counter() - start, 3
        )
    }

    (REPORTS / "rag_evaluation.json").write_text(
        json.dumps(results, indent=2),
        encoding="utf-8"
    )

    (REPORTS / "rag_metadata.json").write_text(
        json.dumps(metadata, indent=2),
        encoding="utf-8"
    )

    print("\n=== RAG METADATA ===")
    print(json.dumps(metadata, indent=2))

    example = retriever.build_context(
        "How do you define delivered GMV?",
        top_k=3
    )

    print("\n=== EXAMPLE RETRIEVED CONTEXT ===")
    print(example["context"])

    print("\nRAG RETRIEVAL ENGINE COMPLETED SUCCESSFULLY.")


if __name__ == "__main__":
    evaluate_retrieval()
