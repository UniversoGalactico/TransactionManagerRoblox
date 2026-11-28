"""Check importable Studio model against the exact reviewed sources."""
from pathlib import Path
import xml.etree.ElementTree as ET
ROOT=Path(__file__).resolve().parents[1]
folder=ET.parse(ROOT/"TransactionManagerTest.rbxmx").getroot().find("Item")
assert folder.attrib["class"]=="Folder"
assert folder.find("Properties/string[@name='Name']").text=="TransactionManagerTest"
actual={}
for item in folder.findall("Item"):
    props=item.find("Properties")
    name=props.find("string[@name='Name']").text
    assert name not in actual
    actual[name]=(item.attrib["class"],props.find("ProtectedString[@name='Source']").text)
    if name=="Smoke": assert props.find("bool[@name='Disabled']").text=="false"
assert actual=={
    "TransactionManager":("ModuleScript",(ROOT/"TransactionManager.lua").read_text()),
    "Smoke":("Script",(ROOT/"tests/Smoke.server.lua").read_text()),
}
print("PASS: Studio model matches both reviewed scripts")
