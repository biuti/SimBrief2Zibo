"""What the saved OFPs (tests/data/ofp) and atis.guru pages (tests/data/atis) are known to contain.

All nine OFPs are the same flight: ENAL -> ENGM, NOZ413, only the SimBrief layout changes.
The winds were checked by hand against the text of each OFP.
"""

ORIGIN, DESTINATION, CALLSIGN = 'ENAL', 'ENGM', 'NOZ413'

# file name -> ofp_layout written by SimBrief
LAYOUTS = {
    'aal': 'AAL', 'aca': 'ACA', 'dal': 'DAL', 'klm': 'KLM', 'lido': 'LIDO',
    'ryr': 'RYR', 'swa': 'SWA', 'thy': 'THY', 'ual': 'UAL 2018',
}

NO_WINDS = [('', '', '')] * 5

# descent winds the plugin has to extract: (flight level, direction/speed, temperature)
WINDS = {
    'aal': NO_WINDS,  # AAL OFPs have no descent winds at all
    'aca': [('350', '253/041', '-62'), ('310', '250/041', '-56'), ('200', '233/035', '-29'),
            ('150', '220/034', '-19'), ('100', '223/033', '-10')],
    'dal': [('350', '250/033', '+15'), ('300', '250/022', '+15'), ('250', '240/019', '+15'),
            ('200', '220/021', '+15'), ('150', '210/024', '+15'), ('100', '210/027', '+15')],  # cut at FL100
    'klm': [('310', '249/025', '+15'), ('200', '216/021', '+15'), ('100', '209/027', '+15')],
    'lido': [('350', '195/008', '-62'), ('310', '174/017', '-57'), ('200', '172/018', '-32'),
             ('150', '170/012', '-19'), ('100', '151/009', '-10')],
    'ryr': [('350', '232/038', '-62'), ('310', '233/034', '-54'), ('200', '217/026', '-30'),
            ('150', '211/031', '-20'), ('100', '220/028', '-10')],
    'swa': [('340', '250/033', '-61'), ('300', '250/022', '-51'), ('240', '240/018', '-37'),
            ('180', '210/023', '-26'), ('100', '210/027', '-09'), ('050', '220/023', '-07')],
    'thy': [('350', '232/038', '-62'), ('310', '233/034', '-54'), ('200', '217/026', '-30'),
            ('150', '211/031', '-20'), ('100', '220/028', '-10')],
    'ual': [('390', '259/032', '+15'), ('340', '251/033', '+15'), ('300', '248/022', '+15'),
            ('240', '237/018', '+15')],
}

# SID / STAR lines extracted from the route "GIGI1F GIGIR KEMIV BELGU BELG3M" (LIDO: BELG3L, runway 01L)
DEPARTURE = ['DEPRWY RW24', 'SID GIGI1F', 'SIDTRANS GIGIR']
ARRIVAL = ['DESRWY RW19R', 'STAR BELG3M', 'STARTRANS BELGU']
ARRIVAL_LIDO = ['DESRWY RW01L', 'STAR BELG3L', 'STARTRANS BELGU']

# a minimal X-Plane fms file, as downloaded from SimBrief
FMS = """I
1100 Version
CYCLE 2511
ADEP {origin}
ADES {destination}
NUMENR 3
1 {origin} ADEP 0.000000 69.976 23.371
"""
