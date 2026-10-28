def build_decay_tree(nuclides, start, first_mode):
    """
    Рекурсивно строит дерево распада от начального нуклида.
    Возвращает структуру в виде словаря:
    { "name": start, "children": [ {"name": ..., "mode": ..., "children": [...]} ] }.
    """
    def recurse(isotope, first_step):
        node = {"name": isotope, "children": []}
        if isotope not in nuclides:
            return node
        if nuclides[isotope].stable:
            return node
        for (mode, child) in nuclides[isotope].decays:
            # Если это первый шаг, фильтруем по выбранному типу распада
            if first_step:
                if mode.lower() != first_mode.lower():
                    continue
            child_node = recurse(child, False)
            node["children"].append({"name": child, "mode": mode, "children": child_node["children"]})
        return node

    return recurse(start, True)
