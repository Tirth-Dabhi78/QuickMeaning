"""Run once, with internet, to save the dictionary next to the app."""
import io
import os
import urllib.request
import zipfile

URL = ("https://raw.githubusercontent.com/nltk/nltk_data/gh-pages/"
       "packages/corpora/wordnet.zip")
folder = os.path.dirname(os.path.abspath(__file__))
data = urllib.request.urlopen(URL, timeout=60).read()
zipfile.ZipFile(io.BytesIO(data)).extractall(folder)
print("Done")
