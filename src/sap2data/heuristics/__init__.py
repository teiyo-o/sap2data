"""Document parsing rules and the helpers used by the review and scoring tools."""

from .. import labels
from ..labels import fold
from .blocks import rebuild
from .columns import (
    Column,
    Line,
    countsUp,
    fit,
    isCount,
    splitHeading,
    splitQuantity,
    twoNames,
    withLineNumber,
    withMaterial,
    withUnit,
)
from .constants import FOREIGN, OTHER_KIND
from .currency import DOLLAR_IN_CANADA, DOLLAR_OPEN, otherMoney
from .discovery import itemsFromGrid
from .documents import leftOut, listPrices, readTwice, splitDocuments, withoutNumber
from .fields import findLabelled, isColumn, isTotal, segments
from .parser import guessTable, parse
from .roles import findRoles, isFree, rowFits, withDiscounts
from .tables import Table
from .values import Values, readValues

__all__ = [
    "Column",
    "DOLLAR_IN_CANADA",
    "DOLLAR_OPEN",
    "FOREIGN",
    "Line",
    "OTHER_KIND",
    "Table",
    "Values",
    "countsUp",
    "findLabelled",
    "findRoles",
    "fit",
    "fold",
    "guessTable",
    "isColumn",
    "isCount",
    "isFree",
    "isTotal",
    "itemsFromGrid",
    "labels",
    "leftOut",
    "listPrices",
    "otherMoney",
    "parse",
    "readTwice",
    "readValues",
    "rebuild",
    "rowFits",
    "segments",
    "splitDocuments",
    "splitHeading",
    "splitQuantity",
    "twoNames",
    "withDiscounts",
    "withLineNumber",
    "withMaterial",
    "withUnit",
    "withoutNumber",
]

# Keep previously exported names available to existing callers.
counts_up = countsUp
find_labelled = findLabelled
find_roles = findRoles
guess_table = guessTable
is_column = isColumn
is_count = isCount
is_free = isFree
is_total = isTotal
items_from_grid = itemsFromGrid
left_out = leftOut
list_prices = listPrices
other_money = otherMoney
read_twice = readTwice
read_values = readValues
row_fits = rowFits
split_documents = splitDocuments
split_heading = splitHeading
split_quantity = splitQuantity
two_names = twoNames
with_discounts = withDiscounts
with_line_number = withLineNumber
with_material = withMaterial
with_unit = withUnit
without_number = withoutNumber

__all__ += [
    "counts_up",
    "find_labelled",
    "find_roles",
    "guess_table",
    "is_column",
    "is_count",
    "is_free",
    "is_total",
    "items_from_grid",
    "left_out",
    "list_prices",
    "other_money",
    "read_twice",
    "read_values",
    "row_fits",
    "split_documents",
    "split_heading",
    "split_quantity",
    "two_names",
    "with_discounts",
    "with_line_number",
    "with_material",
    "with_unit",
    "without_number",
]
