"""Bookkeeping questions that no skill answers yet are declined, not misrouted.

Found on 2026-12-08 (docs/accounting-plan.md): these requests were offered unrelated skills
(a provision to the physics formulas, a Delcredere to the pillar 3a) and none was declined.
Until the accounting skills ship, Python declines them before any model call. When a skill
ships, its requests move from DECLINED to the routing tests of that skill.
"""

from __future__ import annotations

import pytest

from peritus.routing import out_of_scope

BOOKKEEPING = "bookkeeping entries and year-end closing"
FRAMEWORKS = "IFRS, consolidated accounts and business valuation"
TAXES = "income, wealth and property taxes"

DECLINED = [
    (
        "Comment comptabiliser une facture fournisseur de CHF 1'081 TTC payée par banque ?",
        BOOKKEEPING,
    ),
    ("Wie verbuche ich eine Rückstellung für Garantiearbeiten von CHF 5'000?", BOOKKEEPING),
    (
        "Quelle écriture pour un loyer payé d'avance ? Montant en actifs transitoires au 31.12 ?",
        BOOKKEEPING,
    ),
    (
        "Wie hoch ist die Zuweisung an die gesetzliche Gewinnreserve bei CHF 200'000 Gewinn?",
        BOOKKEEPING,
    ),
    ("Delcredere: wie viel darf ich auf Debitoren von CHF 120'000 abschreiben?", BOOKKEEPING),
    ("Quel compte du plan comptable PME pour les frais de leasing d'un véhicule ?", BOOKKEEPING),
    ("Réserve latente sur un stock de marchandises de CHF 90'000 : combien ?", BOOKKEEPING),
    ("Part privée voiture de société 2026 pour un véhicule acheté CHF 48'000 HT ?", BOOKKEEPING),
    ("Impôt anticipé sur un dividende de CHF 100'000 : combien verser à l'AFC ?", BOOKKEEPING),
    ("Quanto accantonare per la tredicesima al 30 giugno?", BOOKKEEPING),
    ("Taux d'intérêt admis par l'AFC sur un prêt actionnaire en 2026 ?", BOOKKEEPING),
    ("Muss ich nach Swiss GAAP FER abschliessen?", FRAMEWORKS),
    ("Wie bilanziere ich Leasing nach IFRS 16?", FRAMEWORKS),
    ("Comment consolider les comptes de nos filiales ?", FRAMEWORKS),
    ("Quanto pagherà la SA di imposta sull'utile in Ticino?", TAXES),
]


@pytest.mark.parametrize(("query", "subject"), DECLINED)
def test_uncovered_bookkeeping_is_declined(query: str, subject: str) -> None:
    assert out_of_scope(query) == subject


@pytest.mark.parametrize(
    "query",
    [
        "Combien de TVA dans une facture de CHF 1'081 TTC au taux normal ?",
        "Wie hoch ist der koordinierte BVG-Lohn 2026 bei CHF 60'000?",
        "Amortissement dégressif d'une machine de CHF 60'000 sur 5 ans, taux AFC ?",
        "Muss meine AG eine ordentliche Revision machen? Bilanzsumme 25 Mio.",
        "QR-Referenz Prüfziffer für 26 Ziffern?",
        # covered since lot 1 (swiss-closing-review, swiss-annual-accounts)
        "Is my company in a capital loss situation under CO 725a?",
        "Ist meine GmbH überschuldet?",
        "Here is our trial balance: what is the profit?",
        # account labels in pasted data are not what the person asks about
        "Jahresgewinn?\nKonto;Bezeichnung;Saldo\n1109;Delkredere;-500\n2600;Rückstellungen;-900",
    ],
)
def test_covered_accounting_questions_still_reach_their_skills(query: str) -> None:
    assert out_of_scope(query) is None
