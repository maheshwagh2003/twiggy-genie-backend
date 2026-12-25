import re

_TOKEN = re.compile(r"[a-z\u0900-\u097f]+(?:'[a-z]+)?")
# At least one of these must appear...
_CORE = {"yes", "y", "yep", "yeah", "yup", "ok", "okay", "sure", "confirm", "confirmed", "proceed", "haan",
         "absolutely", "definitely", "approve", "approved", "ahead", "place", "do",
         "ha", "han", "haa", "bilkul", "theek", "thik", "pakka",
         "हाँ", "हां", "बिल्कुल", "ठीक", "पक्का", "कन्फर्म", "कंफर्म"}
# ...and every other word must be harmless filler. Anything else ("show me cheaper") is NOT approval.
_FILLER = {"please", "pls", "plz", "the", "it", "this", "my", "order", "now", "thanks", "thank", "you", "go",
           "that", "is", "looks", "look", "good", "great", "perfect", "right", "correct", "and", "fine", "all",
           "set", "sounds", "a", "i", "want", "to", "would", "like", "lets", "let's", "get", "on", "kar",
           "ji", "hai", "karo", "kardo", "na",
           "जी", "है", "कर", "दो", "करो", "कीजिए", "कीजिये", "ऑर्डर", "प्लीज़", "प्लीज"}
_BLOCK = {"no", "not", "dont", "don't", "cancel", "stop", "wait", "hold", "nope", "never", "change", "instead", "but",
          "nahi", "nahin", "mat", "ruko", "नहीं", "नही", "मत", "रुको", "रुकिए", "कैंसल"}


def is_affirmative(text: str) -> bool:
    """Fail-closed check that a short user message is an explicit approval."""
    tokens = _TOKEN.findall((text or "").lower().replace("\u2019", "'"))
    if not tokens or len(tokens) > 10:
        return False
    if any(t in _BLOCK for t in tokens):
        return False
    if not all(t in _CORE or t in _FILLER for t in tokens):
        return False
    return any(t in _CORE for t in tokens)