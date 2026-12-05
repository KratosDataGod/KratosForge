"""Microsoft Fabric Apps in App Studio (Preview, WR-771 onward): the app manifest and reading a Rayfin project.

A Fabric App is the ``AppBackend`` item that Microsoft's Rayfin SDK and CLI build and deploy. App Studio
keeps each app's choices in a versioned manifest (manifest.py) and reads an existing Rayfin project into
one (rayfin_project.py). Nothing in this package runs a program, calls Fabric or writes to the project.
The plan is docs/app-studio/program/.
"""
