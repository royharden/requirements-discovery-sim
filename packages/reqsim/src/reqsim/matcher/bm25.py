"""BM25 with positive Robertson IDF, computed within the asked owner's corpus."""

from collections import Counter
import math

from .port import LexicalMatcher, tokenize


class BM25Matcher(LexicalMatcher):
    algorithm = "bm25"

    def score(self, role_id: str, question: str) -> tuple[tuple[str, float], ...]:
        documents = tuple(d for d in self.documents if d.owner_role == role_id)
        if not documents:
            return ()
        corpus = [Counter(tokenize(d.text, self.config)) for d in documents]
        lengths = [sum(doc.values()) for doc in corpus]
        average = sum(lengths) / len(lengths)
        query = sorted(set(tokenize(question, self.config)))
        scores = []
        for document, frequencies, length in zip(documents, corpus, lengths, strict=True):
            score = 0.0
            for term in query:
                frequency = frequencies[term]
                if not frequency or not average:
                    continue
                count = sum(term in doc for doc in corpus)
                idf = math.log(1 + (len(corpus) - count + 0.5) / (count + 0.5))
                denominator = frequency + self.config.k1 * (1 - self.config.b + self.config.b * length / average)
                score += idf * frequency * (self.config.k1 + 1) / denominator
            scores.append((document.fact_id, score))
        return tuple(sorted(scores, key=lambda item: (-item[1], item[0])))
