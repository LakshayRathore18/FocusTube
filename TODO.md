timestamps

## RAG roadmap

- Verify BM25 migration `0006` and hybrid retrieval on the intended deployment before enabling the flag there.
- Collect 50–100 labeled semantic, exact technical and multilingual queries from representative transcripts. Compare dense, BM25, RRF, and RRF plus BGE reranking at six final passages. Review the multilingual results, pair-limit fallbacks and latency before enabling reranking broadly.
- Keep course-wide and personal-note retrieval and approximate vector search for later evaluation.
