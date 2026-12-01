"""Descent winds: one parser per OFP layout, checked on the saved OFPs"""

import pytest

import expected
from PI_SimBrief2Zibo.scripts.simbrief import extract_descent_winds, no_winds


def winds_of(root):
    return extract_descent_winds(root.findtext('text/plan_html'), root.findtext('params/ofp_layout'))


@pytest.mark.parametrize('name', expected.WINDS)
def test_winds_of_every_saved_ofp(name, ofp_root):
    root = ofp_root(name)
    assert root.findtext('params/ofp_layout') == expected.LAYOUTS[name]
    assert winds_of(root) == expected.WINDS[name]


def test_aal_has_no_winds_at_all(ofp_root):
    """AAL OFPs only have winds per waypoint: nothing to uplink, and nothing is wrong"""
    assert winds_of(ofp_root('aal')) == no_winds() == expected.NO_WINDS


def test_dal_is_cut_at_fl100(ofp_root):
    # the OFP goes down to FL050
    assert [w[0] for w in winds_of(ofp_root('dal'))][-1] == '100'


@pytest.mark.parametrize('layout', ['LIDO', 'RYR', 'THY', 'ACA', 'XRYRX'])
def test_lido_like_layouts_are_matched_by_substring(layout, ofp_root):
    source = ofp_root('lido').findtext('text/plan_html')
    assert extract_descent_winds(source, layout) == expected.WINDS['lido']


@pytest.mark.parametrize('layout', ['QFA', 'AAL', 'EZY', '', 'something new'])
def test_layouts_without_a_parser_give_empty_winds(layout):
    assert extract_descent_winds('DESCENT WINDS whatever', layout) == no_winds()


@pytest.mark.parametrize('layout', ['LIDO', 'DAL', 'SWA', 'KLM', 'UAL 2018'])
def test_unreadable_source_gives_empty_winds_and_a_log_line(layout, xp):
    assert extract_descent_winds('nothing useful here', layout) == no_winds()
    assert any('descent winds parsing failed' in m and layout in m for m in xp.logged)


@pytest.mark.parametrize('layout', ['LIDO', 'DAL', 'SWA', 'KLM', 'UAL 2018'])
@pytest.mark.parametrize('source', [None, ''])
def test_no_source_gives_empty_winds(layout, source):
    assert extract_descent_winds(source, layout) == no_winds()


def test_the_empty_winds_are_five_blank_rows():
    assert no_winds() == [('', '', '')] * 5


# ---- SWA: the real OFP has no blank line after the table, an old format had one --------------------

def test_swa_table_is_followed_by_html_on_the_same_line():
    source = ('DESCENT WINDS\n   34000       30000\n 25/033M61   25/022M51   <h2 style="page-break-after: always;"> </h2>\n'
              '<span>RWYS:</span> 06/24 more 11111 22222 text\n')
    assert extract_descent_winds(source, 'SWA') == [('340', '250/033', '-61'), ('300', '250/022', '-51')]


def test_swa_with_a_blank_line_after_the_table():
    source = 'DESCENT WINDS\n   34000   30000\n 25/033M61   25/022P51\n\nnext section'
    assert extract_descent_winds(source, 'SWA') == [('340', '250/033', '-61'), ('300', '250/022', '+51')]


# ---- UAL / DAL / KLM edge cases ---------------------------------------------------------------------------

UAL = ('DESCENT WINDS</tr><tr><td>FL240</td><td>270/45</td><td>{t1}</td></tr><tr><td>FL200</td><td>270/40</td><td>-10</td></tr>'
       '<tr><td>FL150</td><td>260/30</td><td>-05</td></tr><tr><td>FL100</td><td>250/20</td><td>+02</td></tr>'
       '<tr><td>FL050</td><td>240/10</td><td>+05</td></tr><tr>STARTFWZPAD')


@pytest.mark.parametrize('cell', ['', ' ', '   '])
def test_ual_empty_temperature_cell_defaults_to_plus_15(cell):
    winds = extract_descent_winds(UAL.format(t1=cell), 'UAL 2018')
    assert winds[0] == ('240', '270/45', '+15')
    assert winds[1:] == [('200', '270/40', '-10'), ('150', '260/30', '-05'), ('100', '250/20', '+02')]


def test_dal_without_the_fl100_column_is_unreadable():
    source = 'DESCENT FORECAST WINDS\n35000 30000\n25033 25022\n*'
    assert extract_descent_winds(source, 'DAL') == no_winds()
