# JupConjApp

A standalone Render app that screens company first-trade charts for an applying conjunction between the transiting Moon and natal Jupiter at the 9:30am New York market open.

Defaults: 3° orb, applying phase only, tropical zodiac and geocentric positions. It includes Today and Tomorrow buttons, a date picker, optional ticker filtering, closest-orb ranking and CSV export.

Create a Render Blueprint from this repository. Render reads `render.yaml`, prepares the natal Jupiter dataset and starts `jupconjapp.py` through Gunicorn.

For research only; not investment advice.

