"""Structured identifiers: analyzers for values that are not sentences (EPIC 25).

An e-mail address, a phone number or an EAN is one value with parts, not words.
Each analyzer here keeps the original, gives a canonical form, extracts the
parts, checks the value, and is a normal Whoosh analyzer for a ``TEXT`` field::

    from whoosh.fields import TEXT, Schema
    from whoosh_modern.analysis.structured import EmailAnalyzer

    schema = Schema(email=TEXT(analyzer=EmailAnalyzer(), phrase=False))
    EmailAnalyzer().analyze("John.Doe@Example.COM").components["domain"]  # example.com

Indexing and validity are independent: a wrong value is indexed, and can be
found as it was written.
"""

from whoosh_modern.analysis.structured.base import StructuredAnalyzer
from whoosh_modern.analysis.structured.codes import GTINAnalyzer, PostalCodeAnalyzer, UUIDAnalyzer
from whoosh_modern.analysis.structured.company import (
    IBANAnalyzer,
    NIRAnalyzer,
    SIRENAnalyzer,
    SIRETAnalyzer,
    VATAnalyzer,
)
from whoosh_modern.analysis.structured.custom import CustomAnalyzer, StructuredAnalyzerBuilder
from whoosh_modern.analysis.structured.detect import Detection, detect_identifier
from whoosh_modern.analysis.structured.gs1 import (
    GS1Analyzer,
    GS1Element,
    SSCCAnalyzer,
    parse_gs1,
)
from whoosh_modern.analysis.structured.net import EmailAnalyzer, IPAddressAnalyzer, URLAnalyzer
from whoosh_modern.analysis.structured.phone import PhoneNumberAnalyzer
from whoosh_modern.analysis.structured.plugins import (
    AnalyzerPlugin,
    PluginError,
    installed_plugins,
    load_plugins,
)
from whoosh_modern.analysis.structured.query import SearchMode, StructuredQuery
from whoosh_modern.analysis.structured.registry import (
    PRESETS,
    AnalyzerConfigError,
    AnalyzerConflictError,
    StructuredAnalyzerRegistry,
    get_registry,
)
from whoosh_modern.analysis.structured.results import (
    AnalysisResult,
    ValidationResult,
    ValidationStatus,
)
from whoosh_modern.analysis.structured.sketch import (
    CodePart,
    CodeSketch,
    sketch_from_definition,
    sketch_from_examples,
)
from whoosh_modern.analysis.structured.store import DefinitionStore
from whoosh_modern.analysis.structured.trade import (
    ContainerAnalyzer,
    CustomsCodeAnalyzer,
    EORIAnalyzer,
    IncotermAnalyzer,
    MRNAnalyzer,
)
from whoosh_modern.analysis.structured.works import (
    ISBNAnalyzer,
    ISRCAnalyzer,
    ISSNAnalyzer,
    SKUAnalyzer,
    VINAnalyzer,
)

__all__ = [
    "CodePart",
    "CodeSketch",
    "DefinitionStore",
    "sketch_from_definition",
    "sketch_from_examples",
    "PRESETS",
    "SearchMode",
    "StructuredQuery",
    "ContainerAnalyzer",
    "CustomsCodeAnalyzer",
    "EORIAnalyzer",
    "IncotermAnalyzer",
    "MRNAnalyzer",
    "IBANAnalyzer",
    "NIRAnalyzer",
    "SIRENAnalyzer",
    "SIRETAnalyzer",
    "VATAnalyzer",
    "ISBNAnalyzer",
    "ISRCAnalyzer",
    "ISSNAnalyzer",
    "SKUAnalyzer",
    "VINAnalyzer",
    "AnalyzerPlugin",
    "CustomAnalyzer",
    "PluginError",
    "StructuredAnalyzerBuilder",
    "installed_plugins",
    "load_plugins",
    "AnalysisResult",
    "AnalyzerConfigError",
    "AnalyzerConflictError",
    "Detection",
    "EmailAnalyzer",
    "GS1Analyzer",
    "GS1Element",
    "GTINAnalyzer",
    "IPAddressAnalyzer",
    "PhoneNumberAnalyzer",
    "PostalCodeAnalyzer",
    "SSCCAnalyzer",
    "StructuredAnalyzer",
    "StructuredAnalyzerRegistry",
    "URLAnalyzer",
    "UUIDAnalyzer",
    "ValidationResult",
    "ValidationStatus",
    "detect_identifier",
    "get_registry",
    "parse_gs1",
]
