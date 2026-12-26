"""Own rules: rules that a user writes in a YAML file, without Python (decision record 0015).

- :mod:`~dexpi_kg.ownrules.names`: the class, property and link names a rule may use;
- :mod:`~dexpi_kg.ownrules.model`: the parsed rule file;
- :mod:`~dexpi_kg.ownrules.patterns`: text patterns that cannot hang the analyser;
- :mod:`~dexpi_kg.ownrules.parser`: reads and checks a rule file, naming the line of each mistake;
- :mod:`~dexpi_kg.ownrules.evaluate`: turns the rules into rules of the engine;
- :mod:`~dexpi_kg.ownrules.trial`: tries a rule file on drawings (``rules check``, the Rules page).

A rule file is data. Nothing in it is run, imported or fetched.
"""

from dexpi_kg.ownrules.model import OWN_CATEGORY, OWN_KIND, OwnRule, OwnRuleFile
from dexpi_kg.ownrules.parser import OwnRulesError, load_own_rules, parse_own_rules, starter_text

__all__ = [
    "OWN_CATEGORY",
    "OWN_KIND",
    "OwnRule",
    "OwnRuleFile",
    "OwnRulesError",
    "load_own_rules",
    "parse_own_rules",
    "starter_text",
]
