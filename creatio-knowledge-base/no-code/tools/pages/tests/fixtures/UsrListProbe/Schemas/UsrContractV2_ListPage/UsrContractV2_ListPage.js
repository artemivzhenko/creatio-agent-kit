define("UsrContractV2_ListPage", /**SCHEMA_DEPS*/["@creatio-devkit/common"]/**SCHEMA_DEPS*/, function/**SCHEMA_ARGS*/(sdk)/**SCHEMA_ARGS*/ {
	return {
		viewConfigDiff: /**SCHEMA_VIEW_CONFIG_DIFF*/[
  {
    "operation": "merge",
    "name": "AddButton",
    "values": {
      "visible": "$UsrCanAppend"
    }
  },
  {
    "operation": "merge",
    "name": "DataImportButton",
    "values": {
      "visible": "$UsrCanAppend"
    }
  },
  {
    "operation": "merge",
    "name": "DataTable",
    "values": {
      "columns": [
        {
          "id": "6f1c2a10-6b0e-4a51-9d3e-0c1a2b3c4d01",
          "code": "PDS_UsrNumber",
          "caption": "#ResourceString(PDS_UsrNumber)#",
          "dataValueType": 1,
          "readonly": true
        },
        {
          "id": "6f1c2a10-6b0e-4a51-9d3e-0c1a2b3c4d02",
          "code": "PDS_UsrAccount",
          "caption": "#ResourceString(PDS_UsrAccount)#",
          "dataValueType": 10
        },
        {
          "id": "6f1c2a10-6b0e-4a51-9d3e-0c1a2b3c4d03",
          "code": "PDS_UsrStatus",
          "caption": "#ResourceString(PDS_UsrStatus)#",
          "dataValueType": 10
        },
        {
          "id": "6f1c2a10-6b0e-4a51-9d3e-0c1a2b3c4d04",
          "code": "PDS_UsrStartDate",
          "caption": "#ResourceString(PDS_UsrStartDate)#",
          "dataValueType": 8
        },
        {
          "id": "6f1c2a10-6b0e-4a51-9d3e-0c1a2b3c4d05",
          "code": "PDS_UsrEndDate",
          "caption": "#ResourceString(PDS_UsrEndDate)#",
          "dataValueType": 8
        },
        {
          "id": "6f1c2a10-6b0e-4a51-9d3e-0c1a2b3c4d06",
          "code": "PDS_UsrTotalAmount",
          "caption": "#ResourceString(PDS_UsrTotalAmount)#",
          "dataValueType": 32,
          "readonly": true
        },
        {
          "id": "6f1c2a10-6b0e-4a51-9d3e-0c1a2b3c4d07",
          "code": "PDS_UsrOwner",
          "caption": "#ResourceString(PDS_UsrOwner)#",
          "dataValueType": 10
        }
      ],
      "features": "$UsrListFeatures"
    }
  },
  {
    "operation": "insert",
    "name": "StatusQuickFilter",
    "values": {
      "type": "crt.QuickFilter",
      "config": {
        "caption": "#ResourceString(StatusQuickFilter_config_caption)#",
        "hint": "",
        "icon": "status-icon",
        "iconPosition": "left-icon",
        "entitySchemaName": "UsrContractStatus",
        "defaultValue": []
      },
      "filterType": "lookup",
      "_filterOptions": {
        "expose": [
          {
            "attribute": "StatusQuickFilter_Items",
            "converters": [
              {
                "converter": "crt.QuickFilterAttributeConverter",
                "args": [
                  {
                    "target": {
                      "viewAttributeName": "Items",
                      "filterColumn": "UsrStatus"
                    },
                    "quickFilterType": "lookup"
                  }
                ]
              }
            ]
          }
        ],
        "from": "StatusQuickFilter_Value"
      }
    },
    "parentName": "LeftFilterContainerInner",
    "propertyName": "items",
    "index": 2
  },
  {
    "operation": "insert",
    "name": "AccountQuickFilter",
    "values": {
      "type": "crt.QuickFilter",
      "config": {
        "caption": "#ResourceString(AccountQuickFilter_config_caption)#",
        "hint": "",
        "icon": "person-button-icon",
        "iconPosition": "left-icon",
        "entitySchemaName": "Account",
        "defaultValue": []
      },
      "filterType": "lookup",
      "_filterOptions": {
        "expose": [
          {
            "attribute": "AccountQuickFilter_Items",
            "converters": [
              {
                "converter": "crt.QuickFilterAttributeConverter",
                "args": [
                  {
                    "target": {
                      "viewAttributeName": "Items",
                      "filterColumn": "UsrAccount"
                    },
                    "quickFilterType": "lookup"
                  }
                ]
              }
            ]
          }
        ],
        "from": "AccountQuickFilter_Value"
      }
    },
    "parentName": "LeftFilterContainerInner",
    "propertyName": "items",
    "index": 3
  }
]/**SCHEMA_VIEW_CONFIG_DIFF*/,
		viewModelConfigDiff: /**SCHEMA_VIEW_MODEL_CONFIG_DIFF*/[
  {
    "operation": "merge",
    "path": [
      "attributes"
    ],
    "values": {
      "UsrCanAppend": {
        "value": false
      },
      "UsrListFeatures": {
        "value": {
          "rows": {
            "selection": {
              "enable": false,
              "multiple": false
            }
          },
          "editable": {
            "enable": false,
            "itemsCreation": false,
            "floatingEditPanel": false
          }
        }
      }
    }
  },
  {
    "operation": "merge",
    "path": [
      "attributes",
      "Items",
      "viewModelConfig",
      "attributes"
    ],
    "values": {
      "PDS_UsrNumber": {
        "modelConfig": {
          "path": "PDS.UsrNumber"
        }
      },
      "PDS_UsrAccount": {
        "modelConfig": {
          "path": "PDS.UsrAccount"
        }
      },
      "PDS_UsrStatus": {
        "modelConfig": {
          "path": "PDS.UsrStatus"
        }
      },
      "PDS_UsrStartDate": {
        "modelConfig": {
          "path": "PDS.UsrStartDate"
        }
      },
      "PDS_UsrEndDate": {
        "modelConfig": {
          "path": "PDS.UsrEndDate"
        }
      },
      "PDS_UsrTotalAmount": {
        "modelConfig": {
          "path": "PDS.UsrTotalAmount"
        }
      },
      "PDS_UsrOwner": {
        "modelConfig": {
          "path": "PDS.UsrOwner"
        }
      }
    }
  },
  {
    "operation": "merge",
    "path": [
      "attributes",
      "Items",
      "modelConfig"
    ],
    "values": {
      "sortingConfig": {
        "attributeName": "ItemsSorting",
        "default": [
          {
            "direction": "asc",
            "columnName": "UsrEndDate"
          }
        ]
      },
      "filterAttributes": [
        {
          "name": "FolderTree_active_folder_filter",
          "loadOnChange": true
        },
        {
          "name": "Items_PredefinedFilter",
          "loadOnChange": true
        },
        {
          "name": "LookupQuickFilterByTag_Items",
          "loadOnChange": true
        },
        {
          "name": "SearchFilter_Items",
          "loadOnChange": true
        },
        {
          "name": "StatusQuickFilter_Items",
          "loadOnChange": true
        },
        {
          "name": "AccountQuickFilter_Items",
          "loadOnChange": true
        }
      ]
    }
  }
]/**SCHEMA_VIEW_MODEL_CONFIG_DIFF*/,
		modelConfigDiff: /**SCHEMA_MODEL_CONFIG_DIFF*/[
  {
    "operation": "merge",
    "path": [
      "dataSources",
      "PDS",
      "config"
    ],
    "values": {
      "entitySchemaName": "UsrContract",
      "attributes": {
        "UsrNumber": {
          "path": "UsrNumber"
        },
        "UsrAccount": {
          "path": "UsrAccount"
        },
        "UsrStatus": {
          "path": "UsrStatus"
        },
        "UsrStartDate": {
          "path": "UsrStartDate"
        },
        "UsrEndDate": {
          "path": "UsrEndDate"
        },
        "UsrTotalAmount": {
          "path": "UsrTotalAmount"
        },
        "UsrOwner": {
          "path": "UsrOwner"
        }
      }
    }
  }
]/**SCHEMA_MODEL_CONFIG_DIFF*/,
		handlers: /**SCHEMA_HANDLERS*/[
			{
				// [SC-001] Edit controls follow the user's operation rights, read by the level-3 service.
				request: "crt.HandleViewModelInitRequest",
				handler: async (request, next) => {
					const result = await next?.handle(request);
					const response = await new sdk.HttpClientService().get("/rest/UsrContractService/Permissions");
					const body = typeof response?.body === "string" ? JSON.parse(response.body) : (response?.body || {});
					const canEdit = body.contractCanEdit === true;
					request.$context.UsrCanAppend = body.contractCanAppend === true;
					request.$context.UsrListFeatures = {
						rows: {selection: {enable: canEdit || body.contractCanDelete === true, multiple: true}},
						editable: {enable: canEdit, itemsCreation: false, floatingEditPanel: false}
					};
					return result;
				}
			}
		]/**SCHEMA_HANDLERS*/,
		converters: /**SCHEMA_CONVERTERS*/{}/**SCHEMA_CONVERTERS*/,
		validators: /**SCHEMA_VALIDATORS*/{}/**SCHEMA_VALIDATORS*/
	};
});
