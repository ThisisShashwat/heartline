"""The names of everything heartline prints as JSON (backlog T090, docs/schemas.md).

Every `--json` output, every API answer and the model file name themselves with a `schema` string,
`heartline.<name>/<major>`, and `registry` lists each name with the model that describes it. This
package imports nothing of heartline: the registry holds the models as `module:Class` text and
imports one only when its schema is built, so it can be read where the detector's extra is not
installed.
"""
