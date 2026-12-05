"""Compare retrieval ranks on small multilingual examples using live Cloudflare."""

import argparse
import asyncio
from math import fsum

from app.config import get_settings
from app.services.rag_chunking import chunks
from app.services.rag_embeddings import embed_documents, embed_query
from app.services.rag_errors import RagError

ENGLISH = {
    "photosynthesis": "Plants use sunlight to turn water and carbon dioxide into sugars. "
    "This process is called photosynthesis and releases oxygen.",
    "gravity": "Gravity attracts masses toward each other and keeps planets in orbit.",
    "fractions": "A fraction represents part of a whole. The denominator gives the number of equal parts.",
    "respiration": "Cells break down glucose to release usable energy in cellular respiration.",
}
HINDI = {
    "photosynthesis": "पौधे सूर्य के प्रकाश से पानी और कार्बन डाइऑक्साइड को शर्करा में बदलते हैं। "
    "इस प्रक्रिया को प्रकाश संश्लेषण कहते हैं और इसमें ऑक्सीजन निकलती है।",
    "gravity": "गुरुत्वाकर्षण द्रव्यमानों को एक दूसरे की ओर खींचता है और ग्रहों को कक्षा में रखता है।",
    "fractions": "भिन्न किसी पूर्ण का हिस्सा दिखाता है। हर बताता है कि कुल कितने बराबर हिस्से हैं।",
    "respiration": "कोशिकाएँ श्वसन के दौरान ग्लूकोज़ तोड़कर ऊर्जा प्राप्त करती हैं।",
}
CASES = (
    ("English to English", "How do plants use sunlight to make sugar?", "en"),
    ("Hindi to Hindi", "पौधे सूर्य के प्रकाश से शर्करा कैसे बनाते हैं?", "hi"),
    ("English to Hindi", "Which process converts sunlight into sugars in plants?", "hi"),
    ("Hinglish to Hindi", "Plants sunlight se sugar kaise banate hain?", "hi"),
)


async def main():
    settings = get_settings()
    indexes = {}
    for language, sections in (("en", ENGLISH), ("hi", HINDI)):
        passages = [
            (topic, passage)
            for topic, text in sections.items()
            for _, _, passage in chunks(
                text, settings.rag_chunk_size_tokens, settings.rag_chunk_overlap_tokens
            )
        ]
        vectors = await embed_documents([passage for _, passage in passages])
        indexes[language] = list(zip(passages, vectors, strict=True))
    hits = 0
    ranks = []
    for name, question, language in CASES:
        query = await embed_query(question)
        ranking = sorted(
            (
                (fsum(a * b for a, b in zip(query, vector, strict=True)), topic)
                for (topic, _), vector in indexes[language]
            ),
            key=lambda match: match[0],
            reverse=True,
        )
        rank = next(i for i, (_, topic) in enumerate(ranking, 1) if topic == "photosynthesis")
        hits += rank == 1
        ranks.append(rank)
        print(f"{name} | expected passage rank {rank} | top topic {ranking[0][1]}")
    print(f"Hits@1 {hits}/{len(CASES)} | MRR {fsum(1 / rank for rank in ranks) / len(ranks):.3f}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Use your Cloudflare Workers AI quota.")
    if not parser.parse_args().live:
        parser.error("--live is required to call Cloudflare")
    try:
        asyncio.run(main())
    except RagError as exc:
        raise SystemExit(exc.code) from None
