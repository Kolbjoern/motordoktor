import os

# Before Qt starts: tests must not need a screen, or open windows on the developer's.
os.environ["QT_QPA_PLATFORM"] = "offscreen"
