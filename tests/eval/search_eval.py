"""Measure document search: is the right section found, and are unrelated questions left alone?

    python tests/eval/search_eval.py

Runs by words alone, and by words and meaning if the search model is installed.
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import backend.document_indexer as di
from backend import embedding_engine

FILES = {
    "handbook.md": """# Staff handbook
Working hours are 9:30 to 18:00, Monday to Friday.
Annual leave is 24 days a year. Ask your manager at least two weeks before you travel.
If you are ill, message the team channel before 10:00. A doctor's note is needed after three days.
## Expenses
Keep every receipt. Claims are paid with the next salary. Taxis are paid for after 21:00 only.
Meals on client visits are covered up to 900 rupees a day.
## Office
The guest wifi password is maple-42. The front door code is 7719.
The printer on the second floor needs A4 paper and the black cartridge HP 305.""",
    "rent.txt": """Rental agreement for 14 Lake View Road.
The tenant pays 32,000 rupees on the 5th of each month. A late payment adds 500 rupees a day.
The deposit is 96,000 rupees and is returned within 30 days of moving out, minus damage.
Either side can end the agreement with two months of written notice.
Pets are allowed if the neighbours do not complain. Smoking indoors is not allowed.
The landlord repairs the plumbing and wiring. The tenant replaces bulbs and filters.""",
    "orchid.md": """Project Orchid launch plan.
The public launch is on 3 September. Priya owns the website and Tom owns the press list.
The budget is 4.2 lakh, of which 1.1 lakh goes to video.
Risk: the payment provider has not approved our account yet. Without it we cannot sell on day one.
The beta had 212 people. 38 of them paid. The most common complaint was slow sign-up.""",
    "bread.txt": """Sourdough, grandmother's way.
Mix 500 g strong flour, 350 g water, 100 g starter and 10 g salt.
Rest for 30 minutes, then fold four times over two hours. Leave overnight in the fridge.
Bake in a closed pot at 240 degrees for 25 minutes, then 20 minutes without the lid.
If the crumb is dense, the starter was weak or the dough was cold.""",
    "car.md": """Car service log.
12 March: oil and oil filter changed at 41,200 km. 5,400 rupees.
2 July: front brake pads replaced, 3,800 rupees. Left rear tyre repaired.
The next service is due at 51,000 km. The insurance policy ends on 17 November.
The battery is from 2022 and struggles on cold mornings.""",
    "python_notes.md": """Deploy notes.
Run the migration before restarting the API, or the orders endpoint returns error 502.
The staging database is refreshed every Sunday night. Never test emails against production.
Logs are kept for 14 days. The cron job that bills customers runs at 02:15 UTC.""",
}
# question, file, text the found section must hold. The last group shares few words with the file.
QUESTIONS = [
    ("What is the guest wifi password?", "handbook.md", "maple-42"),
    ("How many days of annual leave do I get?", "handbook.md", "24 days"),
    ("How much is the deposit?", "rent.txt", "96,000"),
    ("Who owns the website for Orchid?", "orchid.md", "Priya"),
    ("How much salt goes in the sourdough?", "bread.txt", "10 g salt"),
    ("When does the insurance policy end?", "car.md", "17 November"),
    ("What causes error 502?", "python_notes.md", "migration"),
    ("When were the brake pads replaced?", "car.md", "2 July"),
    ("Which cartridge does the printer need?", "handbook.md", "HP 305"),
    ("How many people paid in the beta?", "orchid.md", "38"),
    ("How do I get online as a visitor at work?", "handbook.md", "maple-42"),
    ("Can I keep a dog in the flat?", "rent.txt", "Pets"),
    ("How much holiday am I entitled to?", "handbook.md", "24 days"),
    ("What happens if I am behind with my rent?", "rent.txt", "late payment"),
    ("Why might we be unable to take money when we go live?", "orchid.md", "payment provider"),
    ("My loaf came out heavy, what went wrong?", "bread.txt", "dense"),
    ("Why won't my car start in winter?", "car.md", "battery"),
    ("Will the company pay for my cab home?", "handbook.md", "Taxis"),
    ("What time do we charge subscribers?", "python_notes.md", "02:15"),
    ("Who fixes a leaking tap?", "rent.txt", "plumbing"),
]
UNRELATED = [
    "Why is the sky blue?", "Write a haiku about the sea.", "What is 17 times 23?",
    "Explain how photosynthesis works.", "Who wrote Pride and Prejudice?",
    "Give me three names for a cat.", "How do I say thank you in Japanese?",
    "What is the capital of Australia?", "Tell me a joke about penguins.",
    "Suggest a film for tonight.", "How far away is the moon?", "Hi, how are you today?",
]


def run(label: str) -> None:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        docs = Path(tmp) / "docs"
        docs.mkdir()
        for name, text in FILES.items():
            (docs / name).write_text(text, encoding="utf-8")
        index = di.DocumentIndexer(Path(tmp) / "store")
        index.index_folder(docs)
        good = []
        for question, name, fact in QUESTIONS:
            hits = index.search(question, top_k=3)
            good.append(any(h["file_name"] == name and fact in h["chunk_text"] for h in hits))
            if not good[-1]:
                print(f"  missed: {question}  got {[(h['file_name'], round(h['score'], 2)) for h in hits]}")
        noisy = [(q, [(h["file_name"], round(h["score"], 2)) for h in hits])
                 for q in UNRELATED if (hits := index.search(q, top_k=3))]
        for q, hits in noisy:
            print(f"  attached without need: {q}  {hits}")
        print(f"{label}: same words {sum(good[:10])}/10, other words {sum(good[10:])}/10, "
              f"unrelated left alone {len(UNRELATED) - len(noisy)}/{len(UNRELATED)}")
        index._store.close()


if __name__ == "__main__":
    installed = embedding_engine.is_installed()
    di.is_installed = lambda: False
    embed, di.embed = di.embed, lambda text: []
    run("by words")
    if installed:
        di.is_installed, di.embed = embedding_engine.is_installed, embed
        for di._MIN_MEANING in [float(x) for x in sys.argv[1:]] or [di._MIN_MEANING]:
            run(f"by words and meaning (least {di._MIN_MEANING})")
