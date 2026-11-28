"""复测领板演示用的质保批数据。

两个批次共用相近瓦数段，便于演示同距时按质保批编号和原行序排序；
每批保留若干缺测（None），演示缺测不参与领板。
"""


def _line(prefix, powers):
    return [
        {"serial": f"{prefix}-{index:04}", "power_cw": power}
        for index, power in enumerate(powers, 101)
    ]


WARRANTY_FIXTURES = [
    {
        "batch_code": "WB-D3-1124",
        "title": "D3 线质保批（1124 班）",
        "records": _line("D3", [
            40500, 40750, None, 40900, 41900, 42025, 42100, 42101,
            None, None, None, None, 42400, 42500, 42520, 42600,
            41899, 41999, None, 42410,
        ]),
    },
    {
        "batch_code": "WB-A2-1124",
        "title": "A2 线质保批（1124 班）",
        "records": _line("A2", [
            40001, 42122, 0, 42000, None, 41820, None, 42000,
            42001, 41950, None, 42600,
        ]),
    },
]
