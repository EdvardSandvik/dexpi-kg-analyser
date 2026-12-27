# Write your own rules

You can add rules for your company or project without writing Python. A rule file is a text file in
YAML format: it says which elements a rule looks at, what must be true for them, and what the report
says when it is not.

Findings of your own rules have the category **own** in the report. They say what you want, not what DEXPI requires.

## The quick way: the Rules page

1. Start the app with `dexpi-kg serve` and click **Add your own rules**.
2. Click **Start from the example** and change the text.
3. Click **Check and save**. Each mistake is listed with its line; click the line to go there.
4. Choose a drawing and click **Try the rules** to see what each rule looked at and what it found.
5. Go back to the home screen and start an analysis. **Also use my rules** is ticked.

**Download** gives you the file to keep or share. **Choose a rule file** loads one that you got from
someone else.

## The same on the command line

```sh
dexpi-kg rules new my-rules.yaml                  # write the example file
dexpi-kg rules check my-rules.yaml drawing.xml    # check it and try it on a drawing
dexpi-kg analyse drawing.xml --out results --my-rules my-rules.yaml
dexpi-kg rules names nozzle                       # search the names you may use
```

Instead of `--my-rules`, the configuration file can name the rule file, relative to itself:

```toml
[rules]
my_rules = "my-rules.yaml"
```

## A first rule

```yaml
version: 1
prefix: ACME
name: Acme drawing standard

rules:
  - id: ACME-001
    title: Pump tags follow the plant convention
    severity: important
    for_each: Pump
    require:
      property: TagName
      matches: '^P[0-9]{4}$'
    message: "Pump {name} has the tag '{TagName}'. Our pumps are tagged like P4711."
```

Read it as: *for each* pump, *require* that its tag matches the pattern; otherwise report the *message*.

At the top of the file:

| Key | Meaning |
|---|---|
| `version` | Always `1`. |
| `prefix` | 2 to 20 capital letters and digits of your own. Every rule id starts with it. |
| `name` | What the file is called in the report. Optional. |
| `rules` | The list of your rules. |
| `built_in` | Changes to the built-in rules, see below. Optional. |

In a rule:

| Key | Meaning |
|---|---|
| `id` | The prefix, a hyphen, then capital letters and digits: `ACME-001`. |
| `title` | A short name for the rule. |
| `for_each` | The class of element to look at, or a list of classes. Kinds of a class count too: `Pump` includes `CentrifugalPump`. |
| `when` | Optional: look only at the elements for which this condition holds. |
| `require` | The condition that must hold. |
| `message` | What the report says about an element that fails. |
| `severity` | `critical`, `important` or `minor` (the default). |
| `why`, `fix`, `source` | Optional texts for the report: the reason, how to correct it, and where the requirement is written. |
| `enabled` | `false` switches the rule off. |
| `tests` | Optional, see "Test your rules". |

In a message, `{name}` is the name of the element, `{owner}` the element that holds it (the vessel of
a nozzle), and `{TagName}` or any other property its value. A missing value is shown as `(none)`.
Put a text that contains `{`, `:` or `#` in quotes.

## Conditions

**A property** has one of these tests:

| Test | Holds when the value |
|---|---|
| `present: true` | is there (`present: false`: is missing or empty) |
| `equals: MNb` | is exactly this text |
| `one_of: [A, B]` | is one of these texts |
| `matches: '^P[0-9]{4}$'` | matches the pattern as a whole |
| `at_least: 50`, `at_most: 200` | is a number in this range; the two may stand together |

A missing value fails every test except `present: false`. To accept a missing value, combine the test
with `present: false` under `any`.

Numbers are compared as they are written in the file. **Units are not converted**, so test the unit as
well when your drawings mix units.

Properties have the names of the DEXPI specification, such as `TagName` or `PipingClassCode`, and work on
DEXPI 1.3, 1.4 and 2.0 files. For an attribute that only your drawing tool writes, use `custom_property`
with the exact name in the file.

**A link** counts the elements that the element is linked to:

```yaml
link: CONNECTED_TO     # the kind of link
direction: any         # out (the default), in or any
to: OperatedValve              # optional: count only elements of this class
at_least: 1            # the default; at_most is possible too
```

**`unique: TagName`** as the whole `require` reports every element whose value another element, among
those the rule looks at in the same drawing, has too.

**Combine** conditions with `all: [...]`, `any: [...]` and `not:`.

**Patterns** use the usual regular expression signs: `[0-9]{4}` is four digits, `[A-Z]+` one or more capital letters,
`(P|PU)` either text, `.*` anything. `\d` is a digit, and `\.` a real dot.
Upper and lower case differ. Look-ahead, look-behind, back-references and `(?i)` are not supported.

## Examples to copy

```yaml
version: 1
prefix: DEMO
name: Examples from the guide

rules:
  - id: DEMO-001
    title: Every nozzle is connected
    for_each: Nozzle
    require:
      any:                                  # a nozzle may also hold an instrument
        - {link: CONNECTED_TO, direction: any}
        - {link: HAS_SENSING_LOCATION, direction: in}
    message: "Nozzle {name} on {owner} is not connected to anything."

  - id: DEMO-002
    title: Large MNb lines use piping class 80HB13
    severity: important
    for_each: PipingNetworkSegment
    when:
      all:
        - {property: FluidCode, equals: MNb}
        - {property: NominalDiameterNumericalValueRepresentation, at_least: 50}
    require: {property: PipingClassCode, equals: 80HB13}
    message: "Line segment {name} carries MNb in piping class {PipingClassCode}."
    source: Acme piping specification, table 4

  - id: DEMO-003
    title: No two pieces of equipment share a tag
    severity: critical
    for_each: Equipment
    require: {unique: TagName}
    message: "The tag {TagName} is used more than once."

  - id: DEMO-004
    title: Pumps and heat exchangers have a tag
    for_each: [Pump, HeatExchanger]
    require: {property: TagName, present: true}
    message: "{name} has no tag."

  - id: DEMO-005
    title: An insulation thickness, when given, is at least 30
    for_each: PipingNetworkSegment
    require:
      any:
        - {property: InsulationThickness, present: false}
        - {property: InsulationThickness, at_least: 30}
    message: "Line segment {name} has an insulation thickness of {InsulationThickness}."

  - id: DEMO-006
    title: A vessel has at least two nozzles
    for_each: Vessel
    require: {link: HAS_NOZZLE, at_least: 2}
    message: "Vessel {name} has fewer than two nozzles."
```

## Change built-in rules

```yaml
version: 1
built_in:
  META-FAIR-007: {enabled: false}
  DEXPI-CONF-031: {severity: important}
```

`dexpi-kg rules list` shows the built-in rules, and `docs/rules/` explains them. When the configuration
file also sets one of these, the configuration file wins.

## Test your rules

Put a drawing beside the rule file and say how many findings the rule must give on it:

```yaml
    tests:
      - {file: good-drawing.xml, findings: 0}
      - {file: bad-drawing.xml, findings: 2}
```

`dexpi-kg rules check my-rules.yaml` runs these tests, and exits with 1 when one fails. The app does not
run them.

When a rule finds nothing, look at **looked at**: 0 means that the drawing has no such element or that
`when` never holds. A note also tells you when none of the elements has the property.

## Share a rule file, and use one from others

A rule file is only read. It cannot run a program, open another file or reach the network, and its patterns
cannot hang the analyser. The drawings named in `tests` must be in the folder of the rule file. What
a file from someone else *can* do is switch built-in rules off; the Rules page and the report say
which ones it changes. The report also records the fingerprint of the file, so that you can tell which version was used.

## What a rule file cannot do

- Calculate, convert units or compare two properties with each other.
- Follow a line over several steps ("somewhere downstream there is a check valve").
- Compare drawings with each other or with a list outside the drawing.
- Look at how something is drawn: position, line style, symbols.

Such a rule needs Python; see `CONTRIBUTING.md` and `docs/adr/0011-rule-engine-design.md`.
