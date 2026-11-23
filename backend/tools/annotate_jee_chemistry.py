"""Create a private, reproducible chemistry bank with provisional subtopics.

Original archive files are preserved. Source levels 1/2/3 map to pack levels
1/3/5. Subtopics are rule suggestions, not teacher-reviewed or calibrated labels.
"""
import argparse
import json
import re
from collections import Counter
from hashlib import sha256
from pathlib import Path

from backend.app.services.jee_scope import ANNOTATIONS_KEY, EXCLUDED_QUESTION_IDS, chapter_branch
from backend.tools.prepare_jee_pi import text_content

# Ordered, explicit concept vocabulary. Only matching question/solution text is
# used. Figure-only and ambiguous questions retain an explicit mixed label.
RULES = {
    "General Organic Chemistry": [
        ("Stereoisomerism", r"chiral|enantiomer|diastereo|optical|meso|stereoisomer"),
        ("Structural isomerism", r"structural isomer|constitutional isomer|metamer|tautomer"),
        ("Acidity and basicity", r"acidi|basicity|basic strength|strongest base"),
        ("Electronic effects and intermediates", r"resonance|inductive|hyperconjug|carbocation|carbanion|free radical"),
        ("Nomenclature", r"iupac|nomenclature|systematic name"),
        ("Purification and elemental analysis", r"lassaign|lassaigne|kjeldahl|dumas|chromatograph|distillation|crystallisation"),
        ("Reaction mechanisms", r"electrophil|nucleophil|mechanism|bond fission"),
        ("Isomer counting", r"isomer"),
    ],
    "Hydrocarbons": [
        ("Aromaticity and aromatic substitution", r"aromatic|benzene|friedel|huckel|hückel"),
        ("Alkyne reactions", r"alkyne|acetylene|ethyne"),
        ("Alkene reactions", r"alkene|ozonolysis|markovnikov|peroxide|bromine|hydroboration"),
        ("Alkane reactions", r"alkane|wurtz|combustion|chlorination"),
    ],
    "Haloalkanes and Haloarenes": [
        ("Nucleophilic substitution", r"sn.?1|sn.?2|substitution|nucleophil"),
        ("Elimination reactions", r"elimination|dehydrohalogen|alcoholic"),
        ("Haloarene reactions", r"chlorobenzene|haloarene|aryl halide|sandmeyer"),
        ("Organometallic reactions", r"grignard|magnesium|wurtz"),
    ],
    "Alcohols Phenols and Ethers": [
        ("Phenol reactions and acidity", r"phenol|reimer|kolbe"),
        ("Ether synthesis and cleavage", r"ether|williamson"),
        ("Alcohol oxidation", r"oxidation|oxidised|oxidized|pcc|dichromate"),
        ("Alcohol substitution and dehydration", r"dehydrat|lucas|alcohol"),
    ],
    "Aldehydes and Ketones": [
        ("Aldol condensation", r"aldol"), ("Cannizzaro reaction", r"cannizzaro"),
        ("Carbonyl identification tests", r"tollens|fehling|iodoform|schiff"),
        ("Carbonyl reduction and oxidation", r"clemmensen|wolff|reduction|oxidation|lialh|nabh"),
        ("Nucleophilic addition to carbonyls", r"addition|grignard|cyanohydrin|oxime|hydrazone"),
    ],
    "Carboxylic Acid Derivatives": [
        ("Carboxylic acid acidity", r"acidi|pka"),
        ("Esterification and hydrolysis", r"ester|hydrolys|saponif"),
        ("Amides and acyl derivatives", r"amide|acyl|anhydride|acid chloride"),
        ("Decarboxylation", r"decarbox|soda lime|hunsdiecker"),
    ],
    "Amines": [
        ("Amine basicity", r"basic|pkb"),
        ("Diazonium salts", r"diazo|sandmeyer|coupling"),
        ("Amine identification", r"carbylamine|hinsberg|nitrous"),
        ("Amine preparation and reactions", r"gabriel|hofmann|hoffmann|amine|aniline"),
    ],
    "Biomolecules": [
        ("Carbohydrates", r"glucose|fructose|sucrose|sugar|starch|cellulose|carbohydrate|maltose|lactose"),
        ("Amino acids and proteins", r"amino acid|protein|peptide|enzyme|zwitter"),
        ("Nucleic acids", r"dna|rna|nucleic|nucleotide|nucleoside"),
        ("Vitamins", r"vitamin|ascorbic|deficiency"),
    ],
    "Polymers": [
        ("Condensation polymers", r"nylon|terylene|bakelite|condensation|polyester"),
        ("Addition polymers", r"addition|polythene|polyethylene|teflon|pvc|polystyrene"),
        ("Rubbers and elastomers", r"rubber|neoprene|buna|vulcan"),
        ("Biodegradable polymers", r"biodegrad|phbv"),
    ],
    "Chemistry in Everyday Life": [
        ("Medicines and drug action", r"drug|antibiotic|antacid|antihistamine|analgesic|tranquili|antiseptic"),
        ("Soaps and detergents", r"soap|detergent|cleansing"),
        ("Food additives", r"sweeten|preservative|saccharin|aspartame"),
    ],
    "Classification of Elements and Periodicity in Properties": [
        ("Ionisation energy", r"ionisation|ionization"),
        ("Electron affinity and electronegativity", r"electron gain|electron affinity|electronegativ"),
        ("Atomic and ionic radii", r"radii|radius|atomic size|ionic size"),
        ("Periodic classification and trends", r"period|group|electronic configuration"),
    ],
    "Chemical Bonding and Molecular Structure": [
        ("Molecular orbital theory", r"molecular orbital|bond order|paramagnet|diamagnet"),
        ("VSEPR and hybridisation", r"hybrid|shape|geometry|geometries|bond angle|lone pair"),
        ("Hydrogen bonding", r"hydrogen bond"),
        ("Dipole moment and polarity", r"dipole|polar"),
        ("Ionic and covalent bonding", r"ionic|covalent|fajan|lattice|lewis|octet"),
    ],
    "Coordination Compounds": [
        ("Coordination isomerism", r"isomer|enantiomer|optical"),
        ("Crystal field theory and magnetism", r"crystal field|splitting|magnetic|unpaired|spin|cfse|colour|color"),
        ("Coordination nomenclature", r"iupac|name|nomenclature"),
        ("Bonding and geometry of complexes", r"hybrid|geometry|shape|valence bond"),
        ("Ligands and coordination number", r"ligand|denticity|coordination number|chelat|werner"),
    ],
    "d and f Block Elements": [
        ("Lanthanoids and actinoids", r"lanthan|actin|contraction"),
        ("Permanganate and dichromate", r"permangan|dichrom|kmno|cr_?2"),
        ("Electronic configuration and magnetism", r"configuration|magnetic|unpaired"),
        ("Oxidation states and transition metal properties", r"oxidation|transition|cataly|colour|color"),
    ],
    "Hydrogen": [
        ("Hydrogen peroxide", r"peroxide|h2o2"),
        ("Water and hardness", r"hardness|hard water|heavy water|water"),
        ("Hydrides and dihydrogen", r"hydride|hydrogen|dihydrogen"),
    ],
    "s Block Elements": [
        ("Alkaline earth metals and compounds", r"calcium|magnesium|barium|beryllium|strontium|plaster|cement|lime"),
        ("Alkali metals and compounds", r"lithium|sodium|potassium|alkali|washing soda|baking"),
        ("Periodic trends and diagonal relationship", r"diagonal|solubility|thermal|trend"),
    ],
    "General Principles and Processes of Isolation of Metals": [
        ("Concentration of ores", r"froth|flotation|leach|concentration|magnetic separation"),
        ("Reduction and refining", r"refin|mond|van arkel|electroly|zone|reduction|ellingham"),
        ("Roasting and calcination", r"roast|calcin"),
        ("Ores and metal extraction", r"ore|extract|bauxite|haematite|hematite"),
    ],
}
P_BLOCK = [
    ("Group 13 and boron compounds", r"boron|borax|diborane|boric|aluminium|aluminum"),
    ("Group 14 and carbon compounds", r"silic|carbon|lead|tin|silicate"),
    ("Group 15 compounds", r"nitrogen|ammonia|nitric|phosph|nitrous"),
    ("Group 16 compounds", r"oxygen|ozone|sulph|sulf"),
    ("Halogens and interhalogens", r"halogen|chlorine|fluorine|bromine|iodine|interhalogen"),
    ("Noble gases", r"xenon|krypton|noble gas|helium|argon"),
]


def annotate(catalog_path, raw_directory, bank, destination):
    if destination.exists():
        raise ValueError("Use a new destination to preserve existing annotations")
    catalog = json.loads(catalog_path.read_bytes())
    index = json.loads((bank / "jee-main-index.json").read_bytes())
    questions, chapters, counts = {}, [], Counter()
    destination.mkdir(parents=True)
    for chapter in index["chapters"]:
        branch = chapter_branch(chapter)
        if not branch:
            continue
        source = raw_directory / (chapter["id"] + ".json")
        source_bytes = source.read_bytes()
        raw = {row["_id"]: row for row in json.loads(source_bytes)}
        rows = json.loads((bank / f"jee-main-{chapter['id']}.json").read_bytes())
        rules = P_BLOCK if chapter["title"].startswith("p Block") else RULES[chapter["title"]]
        rows = [row for row in rows if row["id"] not in EXCLUDED_QUESTION_IDS]
        for row in rows:
            original = raw[row["id"]]
            level = original.get("level")
            if type(level) is not int or level not in (1, 2, 3):
                raise ValueError(f"Invalid source difficulty: {row['id']}")
            prompt = text_content(row["prompt"], [])
            solution = text_content(row.get("solution", ""), [])
            matches = []
            for text in (prompt, solution):
                matches = [label for label, pattern in rules if re.search(pattern, text, re.I)]
                if matches:
                    break
            fallback = not matches
            metadata = {
                "chapter_id": chapter["id"], "chapter": chapter["title"], "branch": branch,
                "subtopic": matches[0] if matches else chapter["title"] + " — mixed concepts",
                "related_subtopics": matches[1:], "difficulty": {1: 1, 2: 3, 3: 5}[level],
                "difficulty_label": {1: "easy", 2: "standard", 3: "hard"}[level],
                "source_level": level, "difficulty_source": "original_bank_level",
                "status": "provisional", "subtopic_source": "chemistry_rules_v1",
                "needs_review": True, "mixed_concepts": fallback,
                "source_sha256": sha256(source_bytes).hexdigest(),
            }
            if row["id"] in questions:
                raise ValueError("Duplicate question ID")
            questions[row["id"]] = metadata
            row.update(difficulty=metadata["difficulty"], subtopic=metadata["subtopic"],
                       annotation_status="provisional")
            counts["questions"] += 1
            counts["mixed_concepts"] += fallback
            counts[metadata["difficulty_label"]] += 1
            counts["eligible_2018_plus"] += row["year"] >= 2018
        (destination / f"jee-main-{chapter['id']}.json").write_text(json.dumps(rows, ensure_ascii=False))
        chapters.append({**chapter, "count": len(rows), "years": sorted({row["year"] for row in rows}),
                         "year_counts": dict(Counter(str(row["year"]) for row in rows))})
    if not questions:
        raise ValueError("No in-scope questions found")
    # Verify the raw catalog and normalized archive agree on chapter identity.
    expected = {item["id"] for item in catalog if chapter_branch(item)}
    if expected != {item["id"] for item in chapters}:
        raise ValueError("Raw catalog and bank chapter scope disagree")
    (destination / "jee-main-index.json").write_text(json.dumps({
        **index, "chapters": chapters, "total": len(questions)}, ensure_ascii=False))
    (destination / ANNOTATIONS_KEY).write_text(json.dumps({
        "schema_version": 1, "rubric": "source level 1/2/3 mapped to pack difficulty 1/3/5",
        "status": "provisional", "summary": dict(counts), "questions": questions,
    }, ensure_ascii=False, indent=2))
    return dict(counts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalog", type=Path)
    parser.add_argument("raw_directory", type=Path)
    parser.add_argument("bank", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    print(json.dumps(annotate(args.catalog, args.raw_directory, args.bank, args.destination), indent=2))


if __name__ == "__main__":
    main()
