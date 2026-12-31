"""Names vulture reports as unused in src/ that are used, each with the reason (CONTRIBUTING.md, Verification).

vulture reads this file beside src/ (``uvx vulture@2.16.0 src tests/vulture_whitelist.py``): a name
used here counts as used. It is never imported. The checks registered by ``@rule`` (analysis/quality/rules.py,
p6/, dcma/, decm/, integrity.py) are left out by ``ignore_decorators`` in pyproject.toml, not here.
A new entry names its reason; an entry whose name is gone is removed.
"""

from xml.parsers.expat import XMLParserType

from xerscope.analysis.against_baseline.evm import evm_series
from xerscope.analysis.schedule.baseline_resolution import Resolution
from xerscope.analysis.schedule.cpm import CptResult
from xerscope.analysis.schedule.event_fragnet import Event, with_event
from xerscope.analysis.updates.duration_cuts import duration_cuts, finish_without_cuts, uncut_durations_kept
from xerscope.app.base.glossary import unknown_acronyms
from xerscope.app.downloads import anonymizers_built
from xerscope.app.remote_server import app
from xerscope.crosscheck import (
    driving_crosscheck,
    edge_on_another_calendar,
    settled_activities,
    ss_lead_from_held_start,
)
from xerscope.xer.pmxml import XmlBaseline

_ = [
    app,  # app/remote_server.py: the st.App `streamlit run` finds in the file by itself, no module reads it
    # expat calls the handlers assigned to its parser (xer/pmxml.py).
    XMLParserType.StartElementHandler,
    XMLParserType.EndElementHandler,
    XMLParserType.CharacterDataHandler,
    XMLParserType.StartDoctypeDeclHandler,
    # Result fields read by the tests on purpose: the contract the tests pin, not read by the app.
    CptResult.shift_h,  # tests/test_cpm.py, tests/test_reference.py
    Resolution.is_exact,  # tests/test_baseline_resolution.py
    # A field shown by the Debug page through dataclasses.fields(XmlBaseline) (app/xml_baselines.py).
    XmlBaseline.original_project_id,
    # Test-support helpers kept in src/ beside the state they read.
    anonymizers_built,  # tests/test_app.py, tests/test_downloads.py: the anonymizers held in the session
    evm_series,  # tests/test_evm_weekly.py and others: every update on one baseline, what the app's series is held to
    unknown_acronyms,  # tests/test_glossary.py: acronyms of a page text missing from the glossary
    # An event inserted in a plan (ADR-0057): only the tests read these two until the calculation of its impact does.
    with_event,  # tests/test_event_fragnet_blind.py
    Event.without_duration,  # tests/test_event_fragnet_blind.py
    # The comparisons with MPXJ the tests run and the command line does not (crosscheck.py).
    driving_crosscheck,  # tests/test_crosscheck_mpxj.py
    edge_on_another_calendar,  # tests/test_scale_random_network.py: the activities of an open question
    settled_activities,  # tests/test_scale_random_network.py: the activities of a rule P6 settled
    ss_lead_from_held_start,  # tests/test_scale_random_network.py: the activities of an open question
    # Duration cuts followed (analysis/updates/duration_cuts.py): read by tests/test_duration_cuts.py, until the
    # section of the Delay analysis page that shows them.
    duration_cuts,
    finish_without_cuts,
    uncut_durations_kept,
]
