import csv

class Nuclide:
    def __init__(self, name, Z, A, decays, stable=False):
        self.name = name
        self.Z = Z
        self.A = A
        self.decays = decays      # список пар (тип_распада, дочерний_изотоп)
        self.stable = stable

def load_nuclides(file_path):
    nuclides = {}
    with open(file_path, newline='', encoding='utf-8') as csvfile:
        reader = csv.DictReader(csvfile)
        for row in reader:
            name = row["Isotope"]
            Z = int(row["Z"])
            A = int(row["A"])
            stable = row["Stable"].strip().lower() == 'true'
            decays = []
            if row["DecayModes"]:
                parts = row["DecayModes"].split(";")
                for mode_pair in parts:
                    if not mode_pair: 
                        continue
                    mode, prod = mode_pair.split(":")
                    decays.append((mode, prod))
            nuclides[name] = Nuclide(name, Z, A, decays, stable)
    return nuclides
