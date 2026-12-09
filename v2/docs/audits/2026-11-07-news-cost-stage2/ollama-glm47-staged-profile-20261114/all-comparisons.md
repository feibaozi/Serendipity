# Local staged profile experiment: raw comparisons

## O01 编码器

### Source
[
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_robotics_principle.json#n_encoder/description",
    "text": "将电机转角或直线位移转换为数字信号的位置反馈器件，分为光电与磁电等类型。"
  },
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_robotics_principle.json#n_encoder/object_identity/proposal/definition",
    "text": "将电机转角或直线位移转换为数字信号的位置反馈器件，分为光电与磁电等类型。"
  },
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_robotics_principle.json#n_encoder/object_identity/profile_materials/0",
    "text": "编码器为伺服系统提供转子位置反馈，分辨率与稳定性影响低速平稳性。"
  }
]
### Staged facts and classes
{
  "facts": {
    "F1": {
      "segment": "S1",
      "quote": "将电机转角或直线位移转换为数字信号的位置反馈器件，分为光电与磁电等类型。"
    },
    "F2": {
      "segment": "S2",
      "quote": "将电机转角或直线位移转换为数字信号的位置反馈器件，分为光电与磁电等类型。"
    },
    "F3": {
      "segment": "S3",
      "quote": "编码器为伺服系统提供转子位置反馈，分辨率与稳定性影响低速平稳性。"
    }
  },
  "classes": {
    "items": [
      {
        "id": "F1",
        "aspect": "product",
        "stance": "affirmed"
      },
      {
        "id": "F2",
        "aspect": "product",
        "stance": "affirmed"
      },
      {
        "id": "F3",
        "aspect": "product",
        "stance": "affirmed"
      }
    ]
  }
}
### Staged card
{
  "definition": "将电机转角或直线位移转换为数字信号的位置反馈器件，分为光电与磁电等类型。",
  "business": [
    "将电机转角或直线位移转换为数字信号的位置反馈器件，分为光电与磁电等类型。",
    "将电机转角或直线位移转换为数字信号的位置反馈器件，分为光电与磁电等类型。",
    "编码器为伺服系统提供转子位置反馈，分辨率与稳定性影响低速平稳性。"
  ],
  "limits": []
}
### Previous single-call card
{
  "id": "O1",
  "definition": "将电机转角或直线位移转换为数字信号的位置反馈器件，分为光电与磁电等类型。",
  "business": [
    "伺服电机与机器人关节用高分辨率编码器",
    "为伺服系统提供转子位置反馈"
  ],
  "limits": [
    "仅限伺服电机与机器人关节用高分辨率编码器",
    "分辨率与稳定性影响低速平稳性"
  ],
  "refs": [
    "claim_56402b1400d22a053e7c89ae54c7ff5772313af2a1f84d00991141ab61fa1c0f",
    "claim_90bc19212c590941b6c93c8ac3ac19cdddcf0acb8a36eb7d4f14393f46efa5dd",
    "claim_9eda8a5a312d325a666136081b08b35c6444d87acf0f28d58438774eb9c60d6e",
    "claim_acc0379b509f111c77a75d351444a09ad2bb0b453c3941454ebc4432fc315512"
  ]
}

## O02 机器视觉系统

### Source
[
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_robotics_principle.json#n_machine_vision/description",
    "text": "由光源、镜头、相机与算法软件组成，实现定位、检测与识别的光学感知系统。"
  },
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_robotics_principle.json#n_machine_vision/object_identity/proposal/definition",
    "text": "由光源、镜头、相机与算法软件组成，实现定位、检测与识别的光学感知系统。"
  },
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_robotics_principle.json#n_machine_vision/object_identity/profile_materials/0",
    "text": "机器视觉通过成像与算法完成定位引导和缺陷检测，是机器人柔性上料与装配的基础。"
  }
]
### Staged facts and classes
{
  "facts": {
    "F1": {
      "segment": "S1",
      "quote": "由光源、镜头、相机与算法软件组成，实现定位、检测与识别的光学感知系统。"
    },
    "F2": {
      "segment": "S2",
      "quote": "由光源、镜头、相机与算法软件组成，实现定位、检测与识别的光学感知系统。"
    },
    "F3": {
      "segment": "S3",
      "quote": "机器视觉通过成像与算法完成定位引导和缺陷检测，是机器人柔性上料与装配的基础。"
    }
  },
  "classes": {
    "items": [
      {
        "id": "F1",
        "aspect": "product",
        "stance": "affirmed"
      },
      {
        "id": "F2",
        "aspect": "product",
        "stance": "affirmed"
      },
      {
        "id": "F3",
        "aspect": "business",
        "stance": "affirmed"
      }
    ]
  }
}
### Staged card
{
  "definition": "由光源、镜头、相机与算法软件组成，实现定位、检测与识别的光学感知系统。",
  "business": [
    "由光源、镜头、相机与算法软件组成，实现定位、检测与识别的光学感知系统。",
    "机器视觉通过成像与算法完成定位引导和缺陷检测，是机器人柔性上料与装配的基础。"
  ],
  "limits": []
}
### Previous single-call card
{
  "id": "O1",
  "definition": "由光源、镜头、相机与算法软件组成的光学感知系统。",
  "business": [
    "工业机器人与自动化产线用机器视觉系统",
    "定位引导",
    "缺陷检测",
    "识别"
  ],
  "limits": [
    "仅限工业机器人与自动化产线应用",
    "基于成像与算法实现"
  ],
  "refs": [
    "claim_101b2d57492818215dd68d19418424a9d755c62fad40b41af2161abcbf22b011",
    "claim_2ec2562426e512caf6ed524fbcbb0daeb43a9f497a93343766c5dcb9acfe741e",
    "claim_750c6f2888b4550b766e1e81a869eff07e393e23d613c4fa423cf3275e9e6a54",
    "claim_9c15362992035e38f7e00287f61b2156f66e7eea5078fd7360535056a780e0aa",
    "claim_a1b7c4ab583421b6db04448524f788dcf0be1cb7d0c33d9eef78a329319caa16"
  ]
}

## O03 协作机器人

### Source
[
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_robotics_principle.json#n_cobot/description",
    "text": "具备力限制与碰撞检测、可在人机共享空间安全作业的轻量化机器人整机。"
  },
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_robotics_principle.json#n_cobot/object_identity/proposal/definition",
    "text": "具备力限制与碰撞检测、可在人机共享空间安全作业的轻量化机器人整机。"
  },
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_robotics_principle.json#n_cobot/object_identity/profile_materials/0",
    "text": "协作机器人通过力矩限制与关节力感知实现人机共处作业，部署灵活。"
  }
]
### Staged facts and classes
{
  "facts": {
    "F1": {
      "segment": "S1",
      "quote": "具备力限制与碰撞检测、可在人机共享空间安全作业的轻量化机器人整机。"
    },
    "F2": {
      "segment": "S2",
      "quote": "具备力限制与碰撞检测、可在人机共享空间安全作业的轻量化机器人整机。"
    },
    "F3": {
      "segment": "S3",
      "quote": "协作机器人通过力矩限制与关节力感知实现人机共处作业，部署灵活。"
    }
  },
  "classes": {
    "items": [
      {
        "id": "F1",
        "aspect": "product",
        "stance": "affirmed"
      },
      {
        "id": "F2",
        "aspect": "product",
        "stance": "affirmed"
      },
      {
        "id": "F3",
        "aspect": "product",
        "stance": "affirmed"
      }
    ]
  }
}
### Staged card
{
  "definition": "具备力限制与碰撞检测、可在人机共享空间安全作业的轻量化机器人整机。",
  "business": [
    "协作机器人通过力矩限制与关节力感知实现人机共处作业，部署灵活。"
  ],
  "limits": []
}
### Previous single-call card
{
  "id": "O1",
  "definition": "具备力限制与碰撞检测、可在人机共享空间安全作业的轻量化机器人整机。",
  "business": [
    "人机协作场景作业",
    "通过力矩限制与关节力感知实现人机共处作业",
    "部署灵活"
  ],
  "limits": [
    "仅限人机协作场景",
    "轻量化机器人整机",
    "具备力限制与碰撞检测功能"
  ],
  "refs": [
    "claim_08ebbfd749d905aa5829092e0d00fe11e8f6cd30347f83fcc4b88cd92d4bf9bb",
    "claim_597d82ce040bb51adb03fe8c91a3935c1e8d47fc916c463154d84dcc188056eb",
    "claim_a351708953f2326081cb57a9afa385da54b742c1f3314013935e669894164015"
  ]
}

## O04 自动化产线集成

### Source
[
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_robotics_principle.json#n_auto_line/description",
    "text": "面向客户工艺需求提供机器人工作站与整线设计、安装调试的交钥匙工程服务。"
  },
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_robotics_principle.json#n_auto_line/object_identity/proposal/definition",
    "text": "面向客户工艺需求提供机器人工作站与整线设计、安装调试的交钥匙工程服务。"
  },
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_robotics_principle.json#n_auto_line/object_identity/profile_materials/0",
    "text": "自动化产线集成商根据客户工艺完成机器人选型、夹具设计与整线联调，交付交钥匙工程。"
  }
]
### Staged facts and classes
{
  "facts": {
    "F1": {
      "segment": "S1",
      "quote": "面向客户工艺需求提供机器人工作站与整线设计、安装调试的交钥匙工程服务。"
    },
    "F2": {
      "segment": "S3",
      "quote": "自动化产线集成商根据客户工艺完成机器人选型、夹具设计与整线联调，交付交钥匙工程。"
    },
    "F3": {
      "segment": "S2",
      "quote": "面向客户工艺需求提供机器人工作站与整线设计、安装调试的交钥匙工程服务。"
    }
  },
  "classes": {
    "items": [
      {
        "id": "F1",
        "aspect": "business",
        "stance": "affirmed"
      },
      {
        "id": "F2",
        "aspect": "business",
        "stance": "affirmed"
      },
      {
        "id": "F3",
        "aspect": "business",
        "stance": "affirmed"
      }
    ]
  }
}
### Staged card
{
  "definition": "面向客户工艺需求提供机器人工作站与整线设计、安装调试的交钥匙工程服务。",
  "business": [
    "自动化产线集成商根据客户工艺完成机器人选型、夹具设计与整线联调，交付交钥匙工程。"
  ],
  "limits": []
}
### Previous single-call card
{
  "id": "O1",
  "definition": "面向客户工艺需求提供机器人工作站与整线设计、安装调试的交钥匙工程服务。",
  "business": [
    "机器人工作站与整线设计",
    "安装调试",
    "交钥匙工程服务",
    "根据客户工艺完成机器人选型",
    "夹具设计",
    "整线联调"
  ],
  "limits": [
    "通用制造业自动化产线与工作站集成服务",
    "登记范围，不包含实际量产或订单",
    "研发、规划、试用不能升级为量产或订单",
    "未知占比范围",
    "不包含未核验的业务范围"
  ],
  "refs": [
    "claim_66038ed9ec5a1e0090906c4f02090d8452c074198c4e2cf664ae67c937115985",
    "claim_7c0a88e86d2f79306620ef0fb5aed7033f666f0a8b7aa321ee02f1c1eea78749"
  ]
}

## O05 CT整机

### Source
[
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_medical_principle.json#ct_system/description",
    "text": "CT整机是采用X射线断层扫描与图像重建技术，对人体进行横断面成像的医学影像设备，通常由机架、X射线管、探测器、高压发生器、检查床和重建软件构成。"
  },
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_medical_principle.json#ct_system/object_identity/proposal/definition",
    "text": "CT整机是采用X射线断层扫描与图像重建技术，对人体进行横断面成像的医学影像设备，通常由机架、X射线管、探测器、高压发生器、检查床和重建软件构成。"
  },
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_medical_principle.json#ct_system/object_identity/profile_materials/0",
    "text": "CT整机用于医院影像科、急诊和体检等场景的人体断层成像。"
  },
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_medical_principle.json#ct_system/object_identity/profile_materials/1",
    "text": "整机性能与球管、探测器、高压发生器和重建软件等核心环节相关。"
  }
]
### Staged facts and classes
{
  "facts": {
    "F1": {
      "segment": "S1",
      "quote": "CT整机是采用X射线断层扫描与图像重建技术，对人体进行横断面成像的医学影像设备，通常由机架、X射线管、探测器、高压发生器、检查床和重建软件构成。"
    },
    "F2": {
      "segment": "S3",
      "quote": "CT整机用于医院影像科、急诊和体检等场景的人体断层成像。"
    },
    "F3": {
      "segment": "S4",
      "quote": "整机性能与球管、探测器、高压发生器和重建软件等核心环节相关。"
    }
  },
  "classes": {
    "items": [
      {
        "id": "F1",
        "aspect": "product",
        "stance": "affirmed"
      },
      {
        "id": "F2",
        "aspect": "use_case",
        "stance": "affirmed"
      },
      {
        "id": "F3",
        "aspect": "product",
        "stance": "affirmed"
      }
    ]
  }
}
### Staged card
{
  "definition": "CT整机是采用X射线断层扫描与图像重建技术，对人体进行横断面成像的医学影像设备，通常由机架、X射线管、探测器、高压发生器、检查床和重建软件构成。",
  "business": [],
  "limits": []
}
### Previous single-call card
{
  "id": "O1",
  "definition": "采用X射线断层扫描与图像重建技术，对人体进行横断面成像的医学影像设备，通常由机架、X射线管、探测器、高压发生器、检查床和重建软件构成。",
  "business": [
    "医学影像整机中的计算机断层扫描设备",
    "人体横断面成像"
  ],
  "limits": [
    "性能与球管、探测器、高压发生器和重建软件等核心环节相关",
    "用于医院影像科、急诊和体检等场景"
  ],
  "refs": [
    "claim_1386f57261f31f216422f1b4cc9c787620a69ad91552bc60d1e367e44c63e3e6",
    "claim_36d53ba45800023e76b55cfc6f579cbfcceebfb3692bdad23fdfa90cf9b57d9a",
    "claim_d48fcf03c5427a0e441d5764608998ff54d149c77787219ea8951d13763aed60",
    "claim_f2cf5d4b57bd510c7a14bec1ce3fed34ff3f40091f92d4e629236dec38a3dbfa"
  ]
}

## O06 CT球管

### Source
[
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_medical_principle.json#ct_tube/description",
    "text": "CT球管是CT设备中产生X射线的核心真空器件，通常由阴极、阳极靶、轴承、真空壳体和散热结构等构成。"
  },
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_medical_principle.json#ct_tube/object_identity/proposal/definition",
    "text": "CT球管是CT设备中产生X射线的核心真空器件，通常由阴极、阳极靶、轴承、真空壳体和散热结构等构成。"
  },
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_medical_principle.json#ct_tube/object_identity/profile_materials/0",
    "text": "CT球管通过高速电子轰击阳极靶产生X射线，是CT整机的关键耗材部件。"
  },
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_medical_principle.json#ct_tube/object_identity/profile_materials/1",
    "text": "其热容量、焦点尺寸和寿命影响CT成像质量与运行成本。"
  }
]
### Staged facts and classes
{
  "facts": {
    "F1": {
      "segment": "S1",
      "quote": "CT球管是CT设备中产生X射线的核心真空器件，通常由阴极、阳极靶、轴承、真空壳体和散热结构等构成。"
    },
    "F2": {
      "segment": "S3",
      "quote": "CT球管通过高速电子轰击阳极靶产生X射线，是CT整机的关键耗材部件。"
    },
    "F3": {
      "segment": "S4",
      "quote": "其热容量、焦点尺寸和寿命影响CT成像质量与运行成本。"
    },
    "F4": {
      "segment": "S2",
      "quote": "CT球管是CT设备中产生X射线的核心真空器件，通常由阴极、阳极靶、轴承、真空壳体和散热结构等构成。"
    }
  },
  "classes": {
    "items": [
      {
        "id": "F1",
        "aspect": "product",
        "stance": "affirmed"
      },
      {
        "id": "F2",
        "aspect": "product",
        "stance": "affirmed"
      },
      {
        "id": "F3",
        "aspect": "cost_driver",
        "stance": "affirmed"
      },
      {
        "id": "F4",
        "aspect": "product",
        "stance": "affirmed"
      }
    ]
  }
}
### Staged card
{
  "definition": "CT球管是CT设备中产生X射线的核心真空器件，通常由阴极、阳极靶、轴承、真空壳体和散热结构等构成。",
  "business": [
    "CT球管通过高速电子轰击阳极靶产生X射线，是CT整机的关键耗材部件。"
  ],
  "limits": [
    "其热容量、焦点尺寸和寿命影响CT成像质量与运行成本。"
  ]
}
### Previous single-call card
{
  "id": "O1",
  "definition": "CT设备中产生X射线的核心真空器件，由阴极、阳极靶、轴承、真空壳体和散热结构等构成。",
  "business": [
    "CT设备中的X射线发生球管",
    "通过高速电子轰击阳极靶产生X射线",
    "影响CT成像质量与运行成本的关键部件（热容量、焦点尺寸、寿命）"
  ],
  "limits": [
    "仅限CT设备使用",
    "属于关键耗材部件",
    "未核验其他医疗设备或非医疗领域的应用范围",
    "未核验具体型号、规格或技术参数的量产情况"
  ],
  "refs": [
    "claim_0b3556f31d3aad308a28dd797a7db85c57df8d680fe957d1a6c02fc075e0eb93",
    "claim_0b929840384bbaee6887cf59f0ac1e5512d4730205ca143286e83aa7da67ce46",
    "claim_12882ca90dbe150ae5bbf9c456b9a629acfb47df750838e1d6d214dd19198ee0",
    "claim_52810c05cf25929f887b5251c15a2f5fa7ad5d636fe1ebaf5b04e47562d9acee",
    "claim_cadeb73dba2d38d566846cf4d40abd6eef50e88d3f7d7f58054675ac9ee4b9c4"
  ]
}

## O07 光伏组件

### Source
[
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_photovoltaic_principle.json#pv_module/description",
    "text": "将多片电池片串并联后经玻璃、胶膜、背板与边框封装而成的户外发电单元，输出直流电并具备耐候结构。"
  },
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_photovoltaic_principle.json#pv_module/object_identity/proposal/definition",
    "text": "将多片电池片串并联后经玻璃、胶膜、背板与边框封装而成的户外发电单元，输出直流电并具备耐候结构。"
  },
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_photovoltaic_principle.json#pv_module/object_identity/profile_materials/0",
    "text": "光伏组件由电池片经串焊、层压、装框与测试制成，需通过湿热与机械载荷等可靠性验证，下游为电站与分布式系统。"
  }
]
### Staged facts and classes
{
  "facts": {
    "F1": {
      "segment": "S1",
      "quote": "将多片电池片串并联后经玻璃、胶膜、背板与边框封装而成的户外发电单元，输出直流电并具备耐候结构。"
    },
    "F2": {
      "segment": "S2",
      "quote": "将多片电池片串并联后经玻璃、胶膜、背板与边框封装而成的户外发电单元，输出直流电并具备耐候结构。"
    },
    "F3": {
      "segment": "S3",
      "quote": "光伏组件由电池片经串焊、层压、装框与测试制成，需通过湿热与机械载荷等可靠性验证，下游为电站与分布式系统。"
    }
  },
  "classes": {
    "items": [
      {
        "id": "F1",
        "aspect": "product",
        "stance": "affirmed"
      },
      {
        "id": "F2",
        "aspect": "product",
        "stance": "affirmed"
      },
      {
        "id": "F3",
        "aspect": "downstream",
        "stance": "affirmed"
      }
    ]
  }
}
### Staged card
{
  "definition": "将多片电池片串并联后经玻璃、胶膜、背板与边框封装而成的户外发电单元，输出直流电并具备耐候结构。",
  "business": [
    "光伏组件由电池片经串焊、层压、装框与测试制成，需通过湿热与机械载荷等可靠性验证，下游为电站与分布式系统。"
  ],
  "limits": []
}
### Previous single-call card
{
  "id": "O1",
  "definition": "将多片电池片串并联后经玻璃、胶膜、背板与边框封装而成的户外发电单元，输出直流电并具备耐候结构。",
  "business": [
    "光伏组件由电池片经串焊、层压、装框与测试制成",
    "需通过湿热与机械载荷等可靠性验证",
    "下游为电站与分布式系统"
  ],
  "limits": [
    "输出直流电",
    "户外发电单元",
    "具备耐候结构"
  ],
  "refs": [
    "claim_2d4a3346de7a89770a5f37b6f320bd2ab407e67db5841442b4ac988fd41f9993",
    "claim_3ed40b0de648038f3199090dd0a49515f62fc38af44b6bc71849c76035936ab7",
    "claim_68cd91aef1910af1757160b086103ce9b6a9f53efe39bcfd38517c4f453f85c1",
    "claim_78a703e11936fd7616707e5d6c6d18012f0f8979ce4063014a36422db61e466e",
    "claim_afb8a2aa0b4beca94d716172f3b79b2ff0178c518a0d874511bbfd18da083fac",
    "claim_ca68a1be0812fea031e8521fbc1fb77e36f7b9d7341938081640384fb5e76b38"
  ]
}

## O08 组件检测认证服务

### Source
[
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_photovoltaic_principle.json#module_certification/description",
    "text": "面向光伏组件及零部件提供性能测试、安全认证与准入合规评估的第三方技术服务活动，结果用于市场准入与客户验收。"
  },
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_photovoltaic_principle.json#module_certification/object_identity/proposal/definition",
    "text": "面向光伏组件及零部件提供性能测试、安全认证与准入合规评估的第三方技术服务活动，结果用于市场准入与客户验收。"
  },
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_photovoltaic_principle.json#module_certification/object_identity/profile_materials/0",
    "text": "组件出口需满足目的市场认证要求，检测认证覆盖功率标定、可靠性、安全与环境适应性项目。"
  },
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_photovoltaic_principle.json#module_certification/object_identity/profile_materials/1",
    "text": "主要服务提供方为国际第三方机构与国内认证中心。"
  }
]
### Staged facts and classes
{
  "facts": {
    "F1": {
      "segment": "S1",
      "quote": "面向光伏组件及零部件提供性能测试、安全认证与准入合规评估的第三方技术服务活动，结果用于市场准入与客户验收。"
    },
    "F2": {
      "segment": "S3",
      "quote": "组件出口需满足目的市场认证要求，检测认证覆盖功率标定、可靠性、安全与环境适应性项目。"
    },
    "F3": {
      "segment": "S4",
      "quote": "主要服务提供方为国际第三方机构与国内认证中心。"
    }
  },
  "classes": {
    "items": [
      {
        "id": "F1",
        "aspect": "business",
        "stance": "affirmed"
      },
      {
        "id": "F2",
        "aspect": "business",
        "stance": "affirmed"
      },
      {
        "id": "F3",
        "aspect": "business",
        "stance": "affirmed"
      }
    ]
  }
}
### Staged card
{
  "definition": "面向光伏组件及零部件提供性能测试、安全认证与准入合规评估的第三方技术服务活动，结果用于市场准入与客户验收。",
  "business": [
    "组件出口需满足目的市场认证要求，检测认证覆盖功率标定、可靠性、安全与环境适应性项目。"
  ],
  "limits": []
}
### Previous single-call card
{
  "id": "O1",
  "definition": "面向光伏组件及零部件提供性能测试、安全认证与准入合规评估的第三方技术服务活动。",
  "business": [
    "光伏组件及零部件性能测试",
    "光伏组件及零部件安全认证",
    "光伏组件及零部件准入合规评估"
  ],
  "limits": [
    "服务对象限定为光伏组件及零部件",
    "业务范围未包含非光伏产品检测认证",
    "未核验具体服务提供方资质与市场份额",
    "未包含研发、规划或试用阶段的业务描述"
  ],
  "refs": [
    "claim_0665b90239e33dfd1a9bc67d455c8ddc260fb2add54cc92fba244c37a4975de0",
    "claim_07f566f1b20f8b021efbd6f5f051f0898d9cd920cda5f9aa921ea76368585ba4",
    "claim_66df1bb7910636bce7b09c7d021a78c97dffd5a1e9511c5e97bc3ab6e5b6ee5b",
    "claim_83751fff6317a9d078864d02d54f0bf09d5aa70afa84c10d146c9fde47070415",
    "claim_a1ba6678eef38f84b41841cf65c99ea6ad873f774a50890d2032bc2ad85fdcfa",
    "claim_d0c931e2762a3e108485be15daddc3518ee0003e94a623e58a3ff628593ee50d"
  ]
}

## O09 赣锋锂业

### Source
[
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/accept_power_battery.json#/stock_profiles/0/profile_materials/0",
    "text": "公司业务覆盖锂资源开发、锂盐深加工与锂电池制造，产品包括碳酸锂、氢氧化锂与金属锂；具体产能与客户结构以公司披露为准。"
  }
]
### Staged facts and classes
{
  "facts": {
    "F1": {
      "segment": "S1",
      "quote": "公司业务覆盖锂资源开发、锂盐深加工与锂电池制造，产品包括碳酸锂、氢氧化锂与金属锂；具体产能与客户结构以公司披露为准。"
    }
  },
  "classes": {
    "items": [
      {
        "id": "F1",
        "aspect": "business",
        "stance": "affirmed"
      }
    ]
  }
}
### Staged card
{
  "definition": "公司业务覆盖锂资源开发、锂盐深加工与锂电池制造，产品包括碳酸锂、氢氧化锂与金属锂；具体产能与客户结构以公司披露为准。",
  "business": [],
  "limits": []
}
### Previous single-call card
{
  "id": "O1",
  "definition": "赣锋锂业，一家注册于中国深圳证券交易所的上市公司（股票代码：002460.SZ）。",
  "business": [
    "锂资源开发",
    "锂盐深加工",
    "锂电池制造",
    "碳酸锂生产",
    "氢氧化锂生产",
    "金属锂生产"
  ],
  "limits": [
    "具体产能与客户结构以公司披露为准",
    "登记范围不等于实际经营规模",
    "研发、规划、试用项目未升级量产或订单"
  ],
  "refs": [
    "claim_57ee91ca186ce93bab93618a1b9f6b940c8ff8075a2bd82c204067ffc1a92acc",
    "claim_cf1c37429523d01443bc61d819de634ef33b35a2a715e4e03269f562c62ea8dc"
  ]
}

## O10 通威股份

### Source
[
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_photovoltaic_principle.json#/stock_profiles/0/profile_materials/0",
    "text": "通威股份主营高纯多晶硅料与太阳能电池片，同时经营水产饲料业务，硅料与电池产能规模居行业前列。"
  }
]
### Staged facts and classes
{
  "facts": {
    "F1": {
      "segment": "S1",
      "quote": "通威股份主营高纯多晶硅料与太阳能电池片，同时经营水产饲料业务，硅料与电池产能规模居行业前列。"
    }
  },
  "classes": {
    "items": [
      {
        "id": "F1",
        "aspect": "business",
        "stance": "affirmed"
      }
    ]
  }
}
### Staged card
{
  "definition": "通威股份主营高纯多晶硅料与太阳能电池片，同时经营水产饲料业务，硅料与电池产能规模居行业前列。",
  "business": [],
  "limits": []
}
### Previous single-call card
{
  "id": "O1",
  "definition": "中国A股上市公司（600438.SH），主营高纯多晶硅料与太阳能电池片，同时经营水产饲料业务。",
  "business": [
    "高纯多晶硅料生产",
    "太阳能电池片制造",
    "水产饲料业务"
  ],
  "limits": [
    "硅料与电池产能规模居行业前列（登记范围）",
    "水产饲料业务范围未明确",
    "研发、规划、试用项目未升级量产或订单"
  ],
  "refs": [
    "claim_9cde95a2d0abba56a6d2a57afedf835f2bf90d240ca474e8d3e32e8f3894b637",
    "claim_cf44b968aecf75f50d01164f1a66bf07d258cb49ad012348b696fbb4c0172939"
  ]
}

## O11 北方华创

### Source
[
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_semiconductor_equipment_principle.json#/stock_profiles/0/profile_materials/0",
    "text": "北方华创主营半导体基础装备，产品覆盖刻蚀、薄膜沉积、氧化扩散炉与清洗等前道设备，同时提供真空及锂电热处理装备，是国内品类覆盖较全的半导体设备厂商。"
  }
]
### Staged facts and classes
{
  "facts": {
    "F1": {
      "segment": "S1",
      "quote": "北方华创主营半导体基础装备，产品覆盖刻蚀、薄膜沉积、氧化扩散炉与清洗等前道设备，同时提供真空及锂电热处理装备，是国内品类覆盖较全的半导体设备厂商。"
    }
  },
  "classes": {
    "items": [
      {
        "id": "F1",
        "aspect": "product",
        "stance": "affirmed"
      }
    ]
  }
}
### Staged card
{
  "definition": "北方华创主营半导体基础装备，产品覆盖刻蚀、薄膜沉积、氧化扩散炉与清洗等前道设备，同时提供真空及锂电热处理装备，是国内品类覆盖较全的半导体设备厂商。",
  "business": [],
  "limits": []
}
### Previous single-call card
{
  "id": "O1",
  "definition": "国内A股上市公司（股票代码：002371.SZ），主营半导体基础装备。",
  "business": [
    "半导体基础装备",
    "刻蚀设备",
    "薄膜沉积设备",
    "氧化扩散炉",
    "清洗设备",
    "真空设备",
    "锂电热处理装备"
  ],
  "limits": [
    "主营范围限定于半导体基础装备及真空、锂电热处理装备",
    "未核验其他业务板块的具体占比",
    "研发、规划及试用项目不视为已量产或已获订单"
  ],
  "refs": [
    "claim_13a1c9ec2ed488ac624cbddf92df246e2acfba8e55db9d3868727a4471fd8470",
    "claim_269214e597573354518c98751f2746fce84b4b3e9d955d56ef44446f2794b66c",
    "claim_96245604dd181d62d5e065044fafd8243aebfe5ae83ef2616b7a7f28146dd36f"
  ]
}

## O12 伺服电机

### Source
[
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_robotics_principle.json#n_servo_motor/description",
    "text": "配合驱动器实现闭环位置与速度控制的电机，具备高响应与高转矩密度特性。"
  },
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_robotics_principle.json#n_servo_motor/object_identity/proposal/definition",
    "text": "配合驱动器实现闭环位置与速度控制的电机，具备高响应与高转矩密度特性。"
  },
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_robotics_principle.json#n_servo_motor/object_identity/profile_materials/0",
    "text": "伺服电机与编码器、驱动器构成闭环系统，用于机器人各关节的位置控制。"
  }
]
### Staged facts and classes
{
  "facts": {
    "F1": {
      "segment": "S1",
      "quote": "配合驱动器实现闭环位置与速度控制的电机，具备高响应与高转矩密度特性。"
    },
    "F2": {
      "segment": "S2",
      "quote": "配合驱动器实现闭环位置与速度控制的电机，具备高响应与高转矩密度特性。"
    },
    "F3": {
      "segment": "S3",
      "quote": "伺服电机与编码器、驱动器构成闭环系统，用于机器人各关节的位置控制。"
    }
  },
  "classes": {
    "items": [
      {
        "id": "F1",
        "aspect": "product",
        "stance": "affirmed"
      },
      {
        "id": "F2",
        "aspect": "product",
        "stance": "affirmed"
      },
      {
        "id": "F3",
        "aspect": "use_case",
        "stance": "affirmed"
      }
    ]
  }
}
### Staged card
{
  "definition": "配合驱动器实现闭环位置与速度控制的电机，具备高响应与高转矩密度特性。",
  "business": [
    "伺服电机与编码器、驱动器构成闭环系统，用于机器人各关节的位置控制。"
  ],
  "limits": []
}
### Previous single-call card
{
  "id": "O1",
  "definition": "配合驱动器实现闭环位置与速度控制的电机，具备高响应与高转矩密度特性。",
  "business": [
    "工业机器人与自动化装备用交流伺服电机",
    "配合驱动器实现闭环位置与速度控制",
    "用于机器人各关节的位置控制"
  ],
  "limits": [
    "需与编码器、驱动器构成闭环系统",
    "仅限工业机器人与自动化装备应用范围"
  ],
  "refs": [
    "claim_07c9fb9da200180b96ae7f9f41a299a62cd19297090cddfe20e62fdb370bf904",
    "claim_089f9f46307a178918e047201c757029bed8150f6eb6ab58eaf0023b5dddfe78",
    "claim_59e796db39eca84687593434d92acf51053ce1bf0acce73c64d3785e28566506",
    "claim_ed8e9274f6901d493adb687e0f499552311a53df4865b4fc9ade3a4964403ed9"
  ]
}

## O13 伺服驱动器

### Source
[
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_robotics_principle.json#n_servo_drive/description",
    "text": "将控制指令转换为电机驱动电流并完成闭环调节的电子装置，含功率与算法模块。"
  },
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_robotics_principle.json#n_servo_drive/object_identity/proposal/definition",
    "text": "将控制指令转换为电机驱动电流并完成闭环调节的电子装置，含功率与算法模块。"
  },
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_robotics_principle.json#n_servo_drive/object_identity/profile_materials/0",
    "text": "伺服驱动器完成电流环、速度环与位置环调节，是关节伺服系统核心电子部件。"
  }
]
### Staged facts and classes
{
  "facts": {
    "F1": {
      "segment": "S1",
      "quote": "将控制指令转换为电机驱动电流并完成闭环调节的电子装置，含功率与算法模块。"
    },
    "F2": {
      "segment": "S2",
      "quote": "将控制指令转换为电机驱动电流并完成闭环调节的电子装置，含功率与算法模块。"
    },
    "F3": {
      "segment": "S3",
      "quote": "伺服驱动器完成电流环、速度环与位置环调节，是关节伺服系统核心电子部件。"
    }
  },
  "classes": {
    "items": [
      {
        "id": "F1",
        "aspect": "product",
        "stance": "affirmed"
      },
      {
        "id": "F2",
        "aspect": "product",
        "stance": "affirmed"
      },
      {
        "id": "F3",
        "aspect": "product",
        "stance": "affirmed"
      }
    ]
  }
}
### Staged card
{
  "definition": "将控制指令转换为电机驱动电流并完成闭环调节的电子装置，含功率与算法模块。",
  "business": [
    "将控制指令转换为电机驱动电流并完成闭环调节的电子装置，含功率与算法模块。",
    "将控制指令转换为电机驱动电流并完成闭环调节的电子装置，含功率与算法模块。",
    "伺服驱动器完成电流环、速度环与位置环调节，是关节伺服系统核心电子部件。"
  ],
  "limits": []
}
### Previous single-call card
{
  "id": "O1",
  "definition": "将控制指令转换为电机驱动电流并完成闭环调节的电子装置，含功率与算法模块。",
  "business": [
    "工业机器人关节用伺服驱动器",
    "伺服系统核心电子部件"
  ],
  "limits": [
    "登记范围为工业机器人关节用伺服驱动器",
    "未核验其他应用领域或非关节场景的适用性",
    "未核验量产或订单状态"
  ],
  "refs": [
    "claim_4d9ea9279274bfc29cc5610cb7c27b2ba6b30b2e74f7b9501d475dfdbbaf3df0",
    "claim_c254b9b561fef20f5416cb5a86cff4ac1644990569a2eadd5aa2b2f17d0acb77",
    "claim_e8a3f00fbf7a77887b20e858f5c4c3f6acc269ca3d6310d78b4261bb66b6362d"
  ]
}

## O14 谐波减速器

### Source
[
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_robotics_principle.json#n_harmonic_reducer/description",
    "text": "由柔轮、刚轮与波发生器组成，依靠柔轮弹性变形实现大速比减速的精密传动部件。"
  },
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_robotics_principle.json#n_harmonic_reducer/object_identity/proposal/definition",
    "text": "由柔轮、刚轮与波发生器组成，依靠柔轮弹性变形实现大速比减速的精密传动部件。"
  },
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_robotics_principle.json#n_harmonic_reducer/object_identity/profile_materials/0",
    "text": "谐波减速器体积小、速比大，广泛用于机器人腕部与小臂关节。"
  },
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_robotics_principle.json#n_harmonic_reducer/object_identity/profile_materials/1",
    "text": "柔轮材料与齿形加工精度决定其寿命与回差表现。"
  }
]
### Staged facts and classes
{
  "facts": {
    "F1": {
      "segment": "S1",
      "quote": "由柔轮、刚轮与波发生器组成，依靠柔轮弹性变形实现大速比减速的精密传动部件。"
    },
    "F2": {
      "segment": "S3",
      "quote": "谐波减速器体积小、速比大，广泛用于机器人腕部与小臂关节。"
    },
    "F3": {
      "segment": "S4",
      "quote": "柔轮材料与齿形加工精度决定其寿命与回差表现。"
    },
    "F4": {
      "segment": "S2",
      "quote": "由柔轮、刚轮与波发生器组成，依靠柔轮弹性变形实现大速比减速的精密传动部件。"
    }
  },
  "classes": {
    "items": [
      {
        "id": "F1",
        "aspect": "product",
        "stance": "affirmed"
      },
      {
        "id": "F2",
        "aspect": "use_case",
        "stance": "affirmed"
      },
      {
        "id": "F3",
        "aspect": "product",
        "stance": "affirmed"
      },
      {
        "id": "F4",
        "aspect": "product",
        "stance": "affirmed"
      }
    ]
  }
}
### Staged card
{
  "definition": "由柔轮、刚轮与波发生器组成，依靠柔轮弹性变形实现大速比减速的精密传动部件。",
  "business": [
    "谐波减速器体积小、速比大，广泛用于机器人腕部与小臂关节。"
  ],
  "limits": [
    "柔轮材料与齿形加工精度决定其寿命与回差表现。"
  ]
}
### Previous single-call card
{
  "id": "O1",
  "definition": "由柔轮、刚轮与波发生器组成，依靠柔轮弹性变形实现大速比减速的精密传动部件。",
  "business": [
    "工业机器人用小体积高精度谐波减速器",
    "机器人腕部与小臂关节精密传动"
  ],
  "limits": [
    "体积小、速比大",
    "柔轮材料与齿形加工精度决定寿命与回差表现",
    "未提及其他应用领域或非工业机器人用途"
  ],
  "refs": [
    "claim_1fe888a86461cbb25edbb13e048ee8a4fb02402999d835a957373f7837e15dbe",
    "claim_291924a6a94449ed4ac047c0757cc08d9274bf8d585297c22eb5dfc0eea3656a",
    "claim_3105c8d413ee47a65835c6b384603a217850b3b91f21583651f9f259c3eb4b9b",
    "claim_dc9bc328275025e1106645e4b37316a9694603d465577c0c6a1a9978c1d1128c"
  ]
}

## O15 X射线探测器

### Source
[
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_medical_principle.json#xray_detector/description",
    "text": "X射线探测器是将X射线转换为可读电信号的核心部件，常用于DR、CT和乳腺摄影等医学影像设备，包含闪烁体、光电二极管和读出电路等结构。"
  },
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_medical_principle.json#xray_detector/object_identity/proposal/definition",
    "text": "X射线探测器是将X射线转换为可读电信号的核心部件，常用于DR、CT和乳腺摄影等医学影像设备，包含闪烁体、光电二极管和读出电路等结构。"
  },
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_medical_principle.json#xray_detector/object_identity/profile_materials/0",
    "text": "X射线探测器用于将穿透人体的X射线转换为数字图像信号。"
  },
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_medical_principle.json#xray_detector/object_identity/profile_materials/1",
    "text": "其性能影响医学影像设备的空间分辨率、噪声和剂量水平。"
  }
]
### Staged facts and classes
{
  "facts": {
    "F1": {
      "segment": "S1",
      "quote": "X射线探测器是将X射线转换为可读电信号的核心部件，常用于DR、CT和乳腺摄影等医学影像设备，包含闪烁体、光电二极管和读出电路等结构。"
    },
    "F2": {
      "segment": "S2",
      "quote": "X射线探测器是将X射线转换为可读电信号的核心部件，常用于DR、CT和乳腺摄影等医学影像设备，包含闪烁体、光电二极管和读出电路等结构。"
    },
    "F3": {
      "segment": "S3",
      "quote": "X射线探测器用于将穿透人体的X射线转换为数字图像信号。"
    },
    "F4": {
      "segment": "S4",
      "quote": "其性能影响医学影像设备的空间分辨率、噪声和剂量水平。"
    }
  },
  "classes": {
    "items": [
      {
        "id": "F1",
        "aspect": "product",
        "stance": "affirmed"
      },
      {
        "id": "F2",
        "aspect": "product",
        "stance": "affirmed"
      },
      {
        "id": "F3",
        "aspect": "use_case",
        "stance": "affirmed"
      },
      {
        "id": "F4",
        "aspect": "product",
        "stance": "affirmed"
      }
    ]
  }
}
### Staged card
{
  "definition": "X射线探测器是将X射线转换为可读电信号的核心部件，常用于DR、CT和乳腺摄影等医学影像设备，包含闪烁体、光电二极管和读出电路等结构。",
  "business": [
    "X射线探测器是将X射线转换为可读电信号的核心部件，常用于DR、CT和乳腺摄影等医学影像设备，包含闪烁体、光电二极管和读出电路等结构。",
    "X射线探测器用于将穿透人体的X射线转换为数字图像信号。"
  ],
  "limits": [
    "其性能影响医学影像设备的空间分辨率、噪声和剂量水平。"
  ]
}
### Previous single-call card
{
  "id": "O1",
  "definition": "医学影像设备中的X射线探测与信号转换部件，用于将穿透人体的X射线转换为数字图像信号。",
  "business": [
    "X射线探测与信号转换部件",
    "医学影像设备核心部件（DR、CT、乳腺摄影等）",
    "包含闪烁体、光电二极管和读出电路等结构",
    "影响医学影像设备的空间分辨率、噪声和剂量水平"
  ],
  "limits": [
    "仅限医学影像设备应用",
    "性能参数（空间分辨率、噪声、剂量）受限于材料与结构设计",
    "未核验非医疗领域应用情况"
  ],
  "refs": [
    "claim_95c358493355ab94bcd13fff1f5ee31646d80ff4015a2264f771ca641b845704",
    "claim_b566855cf73902573c2bc7261e49c9eab8c77adfea8eb976463917c1ea0ab016",
    "claim_ebf7084c98a47f9005446ecc110ca45e834abe6a0250b23a71aeda1c984a4aab"
  ]
}

## O16 稀土永磁材料

### Source
[
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_medical_principle.json#rare_earth_magnet/description",
    "text": "稀土永磁材料是以稀土元素与过渡金属形成的永磁材料，常用于电机、磁体和医疗设备中的磁场系统。"
  },
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_medical_principle.json#rare_earth_magnet/object_identity/proposal/definition",
    "text": "稀土永磁材料是以稀土元素与过渡金属形成的永磁材料，常用于电机、磁体和医疗设备中的磁场系统。"
  },
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_medical_principle.json#rare_earth_magnet/object_identity/profile_materials/0",
    "text": "稀土永磁材料可用于电机的励磁和磁体系统，具备较高磁能积。"
  },
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_medical_principle.json#rare_earth_magnet/object_identity/profile_materials/1",
    "text": "其性能与稀土配方、晶界扩散和烧结工艺等相关。"
  }
]
### Staged facts and classes
{
  "facts": {
    "F1": {
      "segment": "S1",
      "quote": "稀土永磁材料是以稀土元素与过渡金属形成的永磁材料，常用于电机、磁体和医疗设备中的磁场系统。"
    },
    "F2": {
      "segment": "S3",
      "quote": "稀土永磁材料可用于电机的励磁和磁体系统，具备较高磁能积。"
    },
    "F3": {
      "segment": "S4",
      "quote": "其性能与稀土配方、晶界扩散和烧结工艺等相关。"
    },
    "F4": {
      "segment": "S2",
      "quote": "稀土永磁材料是以稀土元素与过渡金属形成的永磁材料，常用于电机、磁体和医疗设备中的磁场系统。"
    }
  },
  "classes": {
    "items": [
      {
        "id": "F1",
        "aspect": "product",
        "stance": "affirmed"
      },
      {
        "id": "F2",
        "aspect": "product",
        "stance": "affirmed"
      },
      {
        "id": "F3",
        "aspect": "product",
        "stance": "affirmed"
      },
      {
        "id": "F4",
        "aspect": "product",
        "stance": "affirmed"
      }
    ]
  }
}
### Staged card
{
  "definition": "稀土永磁材料是以稀土元素与过渡金属形成的永磁材料，常用于电机、磁体和医疗设备中的磁场系统。",
  "business": [
    "稀土永磁材料可用于电机的励磁和磁体系统，具备较高磁能积。"
  ],
  "limits": []
}
### Previous single-call card
{
  "id": "O1",
  "definition": "以稀土元素与过渡金属形成的永磁材料，常用于电机、磁体和医疗设备中的磁场系统。",
  "business": [
    "稀土永磁材料",
    "钕铁硼等稀土永磁材料",
    "具备较高磁能积的永磁材料"
  ],
  "limits": [
    "性能与稀土配方、晶界扩散和烧结工艺相关",
    "用于电机、磁体和医疗设备中的磁场系统",
    "用于电机的励磁和磁体系统"
  ],
  "refs": [
    "claim_39b1f3ae3ab656be3ac5efdec344beba9d756f8a97f0eff33336800e2888c561",
    "claim_4f7a2ca61c435f84585e251c34a307179a9a3cec5c83d9dfe5a407845688302a",
    "claim_b0268be022b90f9281e2b6594c7754a7e28d23dfeb495fd32a4ed1eb571968f7",
    "claim_c7ec567e5f0d80c52a5184954be1197c64972536414068919b3fa5f7fffab4be",
    "claim_d7ba82e17fdabdb84687f22d404a233843ece3949fa0427f7ea52672734938e9"
  ]
}

## O17 医学影像设备维保服务

### Source
[
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_medical_principle.json#maintenance_service/description",
    "text": "医学影像设备维保服务是面向CT、MRI、超声和X射线等设备提供巡检、保养、维修、备件更换和性能校准的收费服务活动。"
  },
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_medical_principle.json#maintenance_service/object_identity/proposal/definition",
    "text": "医学影像设备维保服务是面向CT、MRI、超声和X射线等设备提供巡检、保养、维修、备件更换和性能校准的收费服务活动。"
  },
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_medical_principle.json#maintenance_service/object_identity/profile_materials/0",
    "text": "维保服务覆盖设备巡检、故障维修、备件更换和性能校准等环节。"
  },
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_medical_principle.json#maintenance_service/object_identity/profile_materials/1",
    "text": "服务能力与设备装机量、备件供应、工程师网络和远程诊断相关。"
  }
]
### Staged facts and classes
{
  "facts": {
    "F1": {
      "segment": "S1",
      "quote": "医学影像设备维保服务是面向CT、MRI、超声和X射线等设备提供巡检、保养、维修、备件更换和性能校准的收费服务活动。"
    },
    "F2": {
      "segment": "S2",
      "quote": "医学影像设备维保服务是面向CT、MRI、超声和X射线等设备提供巡检、保养、维修、备件更换和性能校准的收费服务活动。"
    },
    "F3": {
      "segment": "S3",
      "quote": "维保服务覆盖设备巡检、故障维修、备件更换和性能校准等环节。"
    },
    "F4": {
      "segment": "S4",
      "quote": "服务能力与设备装机量、备件供应、工程师网络和远程诊断相关。"
    }
  },
  "classes": {
    "items": [
      {
        "id": "F1",
        "aspect": "business",
        "stance": "affirmed"
      },
      {
        "id": "F2",
        "aspect": "business",
        "stance": "affirmed"
      },
      {
        "id": "F3",
        "aspect": "business",
        "stance": "affirmed"
      },
      {
        "id": "F4",
        "aspect": "business",
        "stance": "affirmed"
      }
    ]
  }
}
### Staged card
{
  "definition": "医学影像设备维保服务是面向CT、MRI、超声和X射线等设备提供巡检、保养、维修、备件更换和性能校准的收费服务活动。",
  "business": [
    "维保服务覆盖设备巡检、故障维修、备件更换和性能校准等环节。",
    "服务能力与设备装机量、备件供应、工程师网络和远程诊断相关。"
  ],
  "limits": []
}
### Previous single-call card
{
  "id": "O1",
  "definition": "面向CT、MRI、超声和X射线等医学影像设备的维护保养与维修服务，包含巡检、保养、维修、备件更换和性能校准等收费服务活动。",
  "business": [
    "设备巡检",
    "故障维修",
    "备件更换",
    "性能校准",
    "保养服务"
  ],
  "limits": [
    "服务能力受限于设备装机量、备件供应、工程师网络及远程诊断能力",
    "仅限医学影像设备（CT、MRI、超声、X射线等）",
    "为收费服务活动"
  ],
  "refs": [
    "claim_76c113329d5293b490adafa5c0a3ddae7f3c71b4c96d8697aa4e866b2bcf78f5",
    "claim_8cabe35d188336baf28f58cfc40425ab148b33ba6504f6b2926d86bbbdb9a05e",
    "claim_ee1d9fd54eeab2dc41e7a62876a03e6f792251779e17c20440d771ffd7a38b90"
  ]
}

## O18 远程运维与影像云服务

### Source
[
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_medical_principle.json#remote_service/description",
    "text": "远程运维与影像云服务是通过网络对医学影像设备进行状态监测、远程诊断、软件升级和影像数据云化管理的服务活动。"
  },
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_medical_principle.json#remote_service/object_identity/proposal/definition",
    "text": "远程运维与影像云服务是通过网络对医学影像设备进行状态监测、远程诊断、软件升级和影像数据云化管理的服务活动。"
  },
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_medical_principle.json#remote_service/object_identity/profile_materials/0",
    "text": "远程运维服务可对设备运行状态、故障告警和软件版本进行远程管理。"
  },
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_medical_principle.json#remote_service/object_identity/profile_materials/1",
    "text": "影像云服务涉及影像数据存储、调阅、共享及合规安全等条件。"
  }
]
### Staged facts and classes
{
  "facts": {
    "F1": {
      "segment": "S1",
      "quote": "远程运维与影像云服务是通过网络对医学影像设备进行状态监测、远程诊断、软件升级和影像数据云化管理的服务活动。"
    },
    "F2": {
      "segment": "S2",
      "quote": "远程运维与影像云服务是通过网络对医学影像设备进行状态监测、远程诊断、软件升级和影像数据云化管理的服务活动。"
    },
    "F3": {
      "segment": "S3",
      "quote": "远程运维服务可对设备运行状态、故障告警和软件版本进行远程管理。"
    },
    "F4": {
      "segment": "S4",
      "quote": "影像云服务涉及影像数据存储、调阅、共享及合规安全等条件。"
    }
  },
  "classes": {
    "items": [
      {
        "id": "F1",
        "aspect": "business",
        "stance": "affirmed"
      },
      {
        "id": "F2",
        "aspect": "business",
        "stance": "affirmed"
      },
      {
        "id": "F3",
        "aspect": "business",
        "stance": "affirmed"
      },
      {
        "id": "F4",
        "aspect": "business",
        "stance": "affirmed"
      }
    ]
  }
}
### Staged card
{
  "definition": "远程运维与影像云服务是通过网络对医学影像设备进行状态监测、远程诊断、软件升级和影像数据云化管理的服务活动。",
  "business": [
    "远程运维服务可对设备运行状态、故障告警和软件版本进行远程管理。",
    "影像云服务涉及影像数据存储、调阅、共享及合规安全等条件。"
  ],
  "limits": []
}
### Previous single-call card
{
  "id": "O1",
  "definition": "通过网络对医学影像设备进行状态监测、远程诊断、软件升级和影像数据云化管理的服务活动。",
  "business": [
    "远程运维服务",
    "影像云服务"
  ],
  "limits": [
    "仅限医学影像设备",
    "需具备网络连接条件",
    "影像数据存储、调阅、共享及合规安全需满足特定条件",
    "远程运维服务仅限于设备运行状态、故障告警和软件版本管理",
    "未核验实际市场占有率或客户覆盖范围"
  ],
  "refs": [
    "claim_0caa744873f8651010bdd41ec0f6a927b5f9c570864379fb6e638b0a996afa5b",
    "claim_789e8f4a9640e6d50b75f3ed921e23a5c215a193463a247d56684f69c06b6e8d",
    "claim_81ccfabd08332977bdc1886c4fd27e1e11e331028b66fcb2acf7194ff7ad33cc",
    "claim_8a3c6264330983a494f1a4ddadcf215787ec7b530f8b449ee0214e8b26023c30",
    "claim_e877e4bf8016300304280103504466654c92ccf4bb615e0e3a4523f007649309"
  ]
}

## O19 PACS影像归档与通信系统

### Source
[
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_medical_principle.json#pacs_system/description",
    "text": "PACS影像归档与通信系统是用于医学影像存储、传输、检索和调阅的信息系统，通常与医院影像设备和信息系统集成。"
  },
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_medical_principle.json#pacs_system/object_identity/proposal/definition",
    "text": "PACS影像归档与通信系统是用于医学影像存储、传输、检索和调阅的信息系统，通常与医院影像设备和信息系统集成。"
  },
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_medical_principle.json#pacs_system/object_identity/profile_materials/0",
    "text": "PACS用于医院影像数据的集中存储、调阅和流程管理。"
  },
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_medical_principle.json#pacs_system/object_identity/profile_materials/1",
    "text": "其与CT、MRI、超声等设备及HIS、电子病历系统存在接口关系。"
  }
]
### Staged facts and classes
{
  "facts": {
    "F1": {
      "segment": "S1",
      "quote": "PACS影像归档与通信系统是用于医学影像存储、传输、检索和调阅的信息系统，通常与医院影像设备和信息系统集成。"
    },
    "F2": {
      "segment": "S2",
      "quote": "PACS影像归档与通信系统是用于医学影像存储、传输、检索和调阅的信息系统，通常与医院影像设备和信息系统集成。"
    },
    "F3": {
      "segment": "S3",
      "quote": "PACS用于医院影像数据的集中存储、调阅和流程管理。"
    },
    "F4": {
      "segment": "S4",
      "quote": "其与CT、MRI、超声等设备及HIS、电子病历系统存在接口关系。"
    }
  },
  "classes": {
    "items": [
      {
        "id": "F1",
        "aspect": "business",
        "stance": "affirmed"
      },
      {
        "id": "F2",
        "aspect": "business",
        "stance": "affirmed"
      },
      {
        "id": "F3",
        "aspect": "business",
        "stance": "affirmed"
      },
      {
        "id": "F4",
        "aspect": "business",
        "stance": "affirmed"
      }
    ]
  }
}
### Staged card
{
  "definition": "PACS影像归档与通信系统是用于医学影像存储、传输、检索和调阅的信息系统，通常与医院影像设备和信息系统集成。",
  "business": [
    "其与CT、MRI、超声等设备及HIS、电子病历系统存在接口关系。"
  ],
  "limits": []
}
### Previous single-call card
{
  "id": "O1",
  "definition": "用于医学影像存储、传输、检索和调阅的信息系统，通常与医院影像设备和信息系统集成。",
  "business": [
    "医学影像数据的集中存储",
    "影像数据的传输",
    "影像数据的检索",
    "影像数据的调阅",
    "影像流程管理"
  ],
  "limits": [
    "仅限医院医学影像归档与通信信息系统",
    "需与CT、MRI、超声等设备及HIS、电子病历系统存在接口关系",
    "未核验其他非医院场景的应用范围"
  ],
  "refs": [
    "claim_9a1805784b93e8cd392c44ac276f36a183fc3a2fcf325b371f81830b8d96987a",
    "claim_d0602482b3b869f8a4ada6be0c152dd0dfcad1222c9e5eec22d5ac16facc3741",
    "claim_e21172c116be859c0c7e08c14641b8cf1ff58bb9b1781cd99a66e2738e24c752"
  ]
}

## O20 单晶硅片

### Source
[
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_photovoltaic_principle.json#monocrystalline_wafer/description",
    "text": "由单晶硅棒经切片制成的薄片状硅基底，按尺寸与厚度分规格，作为晶体硅电池的衬底材料。"
  },
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_photovoltaic_principle.json#monocrystalline_wafer/object_identity/proposal/definition",
    "text": "由单晶硅棒经切片制成的薄片状硅基底，按尺寸与厚度分规格，作为晶体硅电池的衬底材料。"
  },
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_photovoltaic_principle.json#monocrystalline_wafer/object_identity/profile_materials/0",
    "text": "单晶硅片由拉晶得到的硅棒经截断、切片、清洗制成，下游为电池片制造，薄片化与大尺寸化是主要工艺方向。"
  }
]
### Staged facts and classes
{
  "facts": {
    "F1": {
      "segment": "S1",
      "quote": "由单晶硅棒经切片制成的薄片状硅基底，按尺寸与厚度分规格，作为晶体硅电池的衬底材料。"
    },
    "F2": {
      "segment": "S2",
      "quote": "由单晶硅棒经切片制成的薄片状硅基底，按尺寸与厚度分规格，作为晶体硅电池的衬底材料。"
    },
    "F3": {
      "segment": "S3",
      "quote": "单晶硅片由拉晶得到的硅棒经截断、切片、清洗制成，下游为电池片制造，薄片化与大尺寸化是主要工艺方向。"
    }
  },
  "classes": {
    "items": [
      {
        "id": "F1",
        "aspect": "product",
        "stance": "affirmed"
      },
      {
        "id": "F2",
        "aspect": "product",
        "stance": "affirmed"
      },
      {
        "id": "F3",
        "aspect": "product",
        "stance": "affirmed"
      }
    ]
  }
}
### Staged card
{
  "definition": "由单晶硅棒经切片制成的薄片状硅基底，按尺寸与厚度分规格，作为晶体硅电池的衬底材料。",
  "business": [
    "单晶硅片由拉晶得到的硅棒经截断、切片、清洗制成，下游为电池片制造，薄片化与大尺寸化是主要工艺方向。"
  ],
  "limits": []
}
### Previous single-call card
{
  "id": "O1",
  "definition": "由单晶硅棒经切片制成的薄片状硅基底，按尺寸与厚度分规格，作为晶体硅电池的衬底材料。",
  "business": [
    "光伏用单晶硅片",
    "薄片化与大尺寸化工艺",
    "电池片制造"
  ],
  "limits": [
    "仅限晶体硅电池衬底用途",
    "需经拉晶硅棒截断、切片、清洗工序",
    "未核验具体企业产能或市场占有率"
  ],
  "refs": [
    "claim_252fe284e9ba15e14e7baa8ad0ca5f15f62eb1fb66c725aebbdeddb24f15c229",
    "claim_46556f7243bb90ee4e26131c5e1c4758529b0bf06799c0b02f25d19366c2fbcb",
    "claim_585b7d08120705f08a37e7bac53663ed872f77d40642650a6f09a403099c2e9e",
    "claim_8f06fe6e70d630581981b7af9f3fff74ed0ab4f131f16a23ba085d7527d79d66",
    "claim_977d7dd794ad3d0361f899ed3852cf7cf82d3f2d9a52045b246ca33a40a190ef",
    "claim_c0bb29598c7e846fb167c0f5dee9ecabab792e7e3207a7e9205d832066a1bfbe"
  ]
}

## O21 多晶硅料

### Source
[
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_photovoltaic_principle.json#polysilicon_material/description",
    "text": "以工业硅为原料经提纯得到的高纯硅材料，按纯度分级供应单晶拉制与多晶铸锭使用，是硅片制造的基础原料。"
  },
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_photovoltaic_principle.json#polysilicon_material/object_identity/proposal/definition",
    "text": "以工业硅为原料经提纯得到的高纯硅材料，按纯度分级供应单晶拉制与多晶铸锭使用，是硅片制造的基础原料。"
  },
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_photovoltaic_principle.json#polysilicon_material/object_identity/profile_materials/0",
    "text": "多晶硅料经改良西门子法或流化床法提纯，主要下游为单晶硅棒拉制，生产成本受电价与工业硅价格影响。"
  }
]
### Staged facts and classes
{
  "facts": {
    "F1": {
      "segment": "S1",
      "quote": "以工业硅为原料经提纯得到的高纯硅材料"
    },
    "F2": {
      "segment": "S1",
      "quote": "按纯度分级供应单晶拉制与多晶铸锭使用"
    },
    "F3": {
      "segment": "S1",
      "quote": "是硅片制造的基础原料"
    },
    "F4": {
      "segment": "S2",
      "quote": "以工业硅为原料经提纯得到的高纯硅材料"
    },
    "F5": {
      "segment": "S2",
      "quote": "按纯度分级供应单晶拉制与多晶铸锭使用"
    },
    "F6": {
      "segment": "S2",
      "quote": "是硅片制造的基础原料"
    },
    "F7": {
      "segment": "S3",
      "quote": "多晶硅料经改良西门子法或流化床法提纯"
    },
    "F8": {
      "segment": "S3",
      "quote": "主要下游为单晶硅棒拉制"
    },
    "F9": {
      "segment": "S3",
      "quote": "生产成本受电价与工业硅价格影响"
    }
  },
  "classes": {
    "items": [
      {
        "id": "F1",
        "aspect": "product",
        "stance": "affirmed"
      },
      {
        "id": "F2",
        "aspect": "use_case",
        "stance": "affirmed"
      },
      {
        "id": "F3",
        "aspect": "product",
        "stance": "affirmed"
      },
      {
        "id": "F4",
        "aspect": "product",
        "stance": "affirmed"
      },
      {
        "id": "F5",
        "aspect": "use_case",
        "stance": "affirmed"
      },
      {
        "id": "F6",
        "aspect": "product",
        "stance": "affirmed"
      },
      {
        "id": "F7",
        "aspect": "product",
        "stance": "affirmed"
      },
      {
        "id": "F8",
        "aspect": "downstream",
        "stance": "affirmed"
      },
      {
        "id": "F9",
        "aspect": "cost_driver",
        "stance": "affirmed"
      }
    ]
  }
}
### Staged card
{
  "definition": "以工业硅为原料经提纯得到的高纯硅材料",
  "business": [
    "按纯度分级供应单晶拉制与多晶铸锭使用",
    "是硅片制造的基础原料"
  ],
  "limits": []
}
### Previous single-call card
{
  "id": "O1",
  "definition": "以工业硅为原料经提纯得到的高纯硅材料，按纯度分级供应单晶拉制与多晶铸锭使用，是硅片制造的基础原料。",
  "business": [
    "太阳能级与电子级高纯多晶硅（棒状硅与块状硅形态）",
    "单晶硅棒拉制",
    "多晶铸锭"
  ],
  "limits": [
    "生产成本受电价与工业硅价格影响",
    "以工业硅为原料",
    "按纯度分级供应"
  ],
  "refs": [
    "claim_099e350eb7e68f8fbd9e93f6c4ec5f8c63f54466992b3417c635afe3519f4963",
    "claim_5b7669304471c414975e4c5b5ae4d2134c542589d85a84cda0b053d8a9f7d9ce",
    "claim_7f6ec0a26e23ecfbe87ffbb4a178875361bc5966fe9062758a99f6ba6369e670",
    "claim_98b696e56c24a31c34d981467877e7202b9949f694bac33a6d0d18bb3d79cff5",
    "claim_c32dacdc7219b146d43a8cd81d44053460b15f3e81ba7af7cb8018c032def10a",
    "claim_fdf83db5fe72c082a5e577a4f8cb391272a9029f0e23ba167414a621e81dd5f6"
  ]
}

## O22 颗粒硅

### Source
[
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_photovoltaic_principle.json#granular_silicon/description",
    "text": "采用流化床法生产的粒状多晶硅，可直接用于连续加料拉晶，形态为毫米级颗粒，属多晶硅料的工艺分支。"
  },
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_photovoltaic_principle.json#granular_silicon/object_identity/proposal/definition",
    "text": "采用流化床法生产的粒状多晶硅，可直接用于连续加料拉晶，形态为毫米级颗粒，属多晶硅料的工艺分支。"
  },
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_photovoltaic_principle.json#granular_silicon/object_identity/profile_materials/0",
    "text": "颗粒硅以流化床工艺制备，单位电耗较低，需关注粉尘控制与拉晶环节的加料适配性。"
  },
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_photovoltaic_principle.json#granular_silicon/object_identity/profile_materials/1",
    "text": "主要供应主体为协鑫科技等非A股上市公司。"
  }
]
### Staged facts and classes
{
  "facts": {
    "F1": {
      "segment": "S1",
      "quote": "采用流化床法生产的粒状多晶硅，可直接用于连续加料拉晶，形态为毫米级颗粒，属多晶硅料的工艺分支。"
    },
    "F2": {
      "segment": "S3",
      "quote": "颗粒硅以流化床工艺制备，单位电耗较低，需关注粉尘控制与拉晶环节的加料适配性。"
    },
    "F3": {
      "segment": "S4",
      "quote": "主要供应主体为协鑫科技等非A股上市公司。"
    }
  },
  "classes": {
    "items": [
      {
        "id": "F1",
        "aspect": "product",
        "stance": "affirmed"
      },
      {
        "id": "F2",
        "aspect": "product",
        "stance": "affirmed"
      },
      {
        "id": "F3",
        "aspect": "downstream",
        "stance": "affirmed"
      }
    ]
  }
}
### Staged card
{
  "definition": "采用流化床法生产的粒状多晶硅，可直接用于连续加料拉晶，形态为毫米级颗粒，属多晶硅料的工艺分支。",
  "business": [],
  "limits": []
}
### Previous single-call card
{
  "id": "O1",
  "definition": "采用流化床法生产的粒状多晶硅，可直接用于连续加料拉晶，形态为毫米级颗粒，属多晶硅料的工艺分支。",
  "business": [
    "流化床法粒状多晶硅",
    "光伏用致密颗粒料",
    "连续加料拉晶用硅料"
  ],
  "limits": [
    "需关注粉尘控制",
    "需关注拉晶环节的加料适配性",
    "单位电耗较低",
    "主要供应主体为协鑫科技等非A股上市公司"
  ],
  "refs": [
    "claim_3130d438dcbfb26b1f00e5c996fc9c477b27a73c0cd83991aaea5ec7211bb283",
    "claim_3bbc6da3a965dc5b51537b608a5b717c7032cf8273381986790e0eb339fdf77f",
    "claim_4f082f1516715d33e3914856c4cec0b720051b997b339ac06f0a16607db912de",
    "claim_5563d4f88ea7df90e5b16d695ded9d10052c7781959fd3b1217f75ebe4160b9b",
    "claim_b87260d126c34eb343b86d7515bf0ccbc06029a9ccfa37692530bf607a3bc2b8"
  ]
}

## O23 组串式逆变器

### Source
[
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_photovoltaic_principle.json#string_inverter/description",
    "text": "将光伏组串直流电转换为交流电并具备最大功率点跟踪功能的电力电子装置，按功率等级分户用与地面电站机型。"
  },
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_photovoltaic_principle.json#string_inverter/object_identity/proposal/definition",
    "text": "将光伏组串直流电转换为交流电并具备最大功率点跟踪功能的电力电子装置，按功率等级分户用与地面电站机型。"
  },
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_photovoltaic_principle.json#string_inverter/object_identity/profile_materials/0",
    "text": "组串式逆变器完成直流到交流变换并跟踪最大功率点，含功率器件、控制与通信模块，海外市场认证与渠道影响出货结构。"
  }
]
### Staged facts and classes
{
  "facts": {
    "F1": {
      "segment": "S1",
      "quote": "将光伏组串直流电转换为交流电并具备最大功率点跟踪功能的电力电子装置，按功率等级分户用与地面电站机型。"
    },
    "F2": {
      "segment": "S2",
      "quote": "将光伏组串直流电转换为交流电并具备最大功率点跟踪功能的电力电子装置，按功率等级分户用与地面电站机型。"
    },
    "F3": {
      "segment": "S3",
      "quote": "组串式逆变器完成直流到交流变换并跟踪最大功率点，含功率器件、控制与通信模块，海外市场认证与渠道影响出货结构。"
    }
  },
  "classes": {
    "items": [
      {
        "id": "F1",
        "aspect": "product",
        "stance": "affirmed"
      },
      {
        "id": "F2",
        "aspect": "product",
        "stance": "affirmed"
      },
      {
        "id": "F3",
        "aspect": "business",
        "stance": "affirmed"
      }
    ]
  }
}
### Staged card
{
  "definition": "将光伏组串直流电转换为交流电并具备最大功率点跟踪功能的电力电子装置，按功率等级分户用与地面电站机型。",
  "business": [
    "组串式逆变器完成直流到交流变换并跟踪最大功率点，含功率器件、控制与通信模块，海外市场认证与渠道影响出货结构。"
  ],
  "limits": []
}
### Previous single-call card
{
  "id": "O1",
  "definition": "将光伏组串直流电转换为交流电并具备最大功率点跟踪功能的电力电子装置，按功率等级分户用与地面电站机型。",
  "business": [
    "组串式逆变器",
    "海外市场认证与渠道影响出货结构"
  ],
  "limits": [
    "按功率等级分户用与地面电站机型",
    "仅限光伏组串式并网逆变器"
  ],
  "refs": [
    "claim_11d907e35d0d5a40a0c509ea3bd3bc703948b689a0ad0266cc3bfe1928f19853",
    "claim_3d724e55e35e52f264b5a4bef7dca4795308a48e903c214aa451ca7d6839b1d6",
    "claim_3eacf8c4ee3240c85c7cca8636ad06cded52b7ec0631e8588037569d9e5b6c80",
    "claim_83f718b06d7f1fcfc2aef4f79ef817a837400d3f54817756341474684188a213"
  ]
}

## O24 光伏EPC工程服务

### Source
[
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_photovoltaic_principle.json#pv_epc/description",
    "text": "为光伏电站提供设计、设备采购、施工安装与并网调试的工程总承包服务活动，按合同交付具备发电能力的电站。"
  },
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_photovoltaic_principle.json#pv_epc/object_identity/proposal/definition",
    "text": "为光伏电站提供设计、设备采购、施工安装与并网调试的工程总承包服务活动，按合同交付具备发电能力的电站。"
  },
  {
    "source_kind": "domain_config",
    "source_ref": "config/chains/boundary_photovoltaic_principle.json#pv_epc/object_identity/profile_materials/0",
    "text": "光伏EPC覆盖设计、采购与施工全流程，需协调组件供应与并网节点，毛利率与回款周期受项目条件影响。"
  }
]
### Staged facts and classes
{
  "facts": {
    "F1": {
      "segment": "S1",
      "quote": "为光伏电站提供设计、设备采购、施工安装与并网调试的工程总承包服务活动，按合同交付具备发电能力的电站。"
    },
    "F2": {
      "segment": "S2",
      "quote": "为光伏电站提供设计、设备采购、施工安装与并网调试的工程总承包服务活动，按合同交付具备发电能力的电站。"
    },
    "F3": {
      "segment": "S3",
      "quote": "光伏EPC覆盖设计、采购与施工全流程，需协调组件供应与并网节点，毛利率与回款周期受项目条件影响。"
    }
  },
  "classes": {
    "items": [
      {
        "id": "F1",
        "aspect": "business",
        "stance": "affirmed"
      },
      {
        "id": "F2",
        "aspect": "business",
        "stance": "affirmed"
      },
      {
        "id": "F3",
        "aspect": "business",
        "stance": "affirmed"
      }
    ]
  }
}
### Staged card
{
  "definition": "为光伏电站提供设计、设备采购、施工安装与并网调试的工程总承包服务活动，按合同交付具备发电能力的电站。",
  "business": [
    "为光伏电站提供设计、设备采购、施工安装与并网调试的工程总承包服务活动，按合同交付具备发电能力的电站。",
    "为光伏电站提供设计、设备采购、施工安装与并网调试的工程总承包服务活动，按合同交付具备发电能力的电站。",
    "光伏EPC覆盖设计、采购与施工全流程，需协调组件供应与并网节点，毛利率与回款周期受项目条件影响。"
  ],
  "limits": []
}
### Previous single-call card
{
  "id": "O1",
  "definition": "为光伏电站提供设计、设备采购、施工安装与并网调试的工程总承包服务活动，按合同交付具备发电能力的电站。",
  "business": [
    "光伏电站工程总承包",
    "系统集成服务",
    "设计服务",
    "设备采购",
    "施工安装",
    "并网调试"
  ],
  "limits": [
    "业务范围限定于光伏电站领域",
    "毛利率与回款周期受项目条件影响",
    "需协调组件供应与并网节点"
  ],
  "refs": [
    "claim_81f4b8c5aeae4a85b3014b7a02b83ac988ed6db1c1bad4248f3ebb8267b4b7ac",
    "claim_ca21106d146ac2098ee2d7866a065438af13e28203d84c3ef692e02b1754fee7"
  ]
}
