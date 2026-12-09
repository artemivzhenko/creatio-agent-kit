define("UsrContractV3_ListPage", /**SCHEMA_DEPS*/["@creatio-devkit/common"]/**SCHEMA_DEPS*/, function/**SCHEMA_ARGS*/(sdk)/**SCHEMA_ARGS*/ {
	return {
		viewConfigDiff: /**SCHEMA_VIEW_CONFIG_DIFF*/[
			{
				"operation": "merge",
				"name": "MenuItem_ImportFromExcel",
				"values": {
					"clicked": {
						"request": "crt.ImportDataRequest",
						"params": {
							"entitySchemaName": "UsrContract"
						}
					}
				}
			},
			{
				"operation": "merge",
				"name": "FolderTree",
				"values": {
					"sourceSchemaName": "FolderTree",
					"rootSchemaName": "UsrContract"
				}
			},
			{
				"operation": "insert",
				"name": "RunRenewalCheckButton",
				"values": {
					"type": "crt.Button",
					"caption": "#ResourceString(RunRenewalCheckButton_caption)#",
					"color": "default",
					"size": "large",
					"iconPosition": "left-icon",
					"icon": "reload-icon",
					"clicked": {
						"request": "usr.RunRenewalCheckRequest"
					}
				},
				"parentName": "ActionButtonsContainer",
				"propertyName": "items",
				"index": 3
			},
			{
				"operation": "insert",
				"name": "QuickFilterByStatus",
				"values": {
					"type": "crt.QuickFilter",
					"filterType": "lookup",
					"config": {
						"caption": "#ResourceString(QuickFilterByStatus_config_caption)#",
						"hint": "",
						"icon": "filter-column-icon",
						"iconPosition": "left-icon",
						"defaultValue": [],
						"entitySchemaName": "UsrContractStatus",
						"recordsFilter": null
					},
					"_filterOptions": {
						"expose": [
							{
								"attribute": "QuickFilterByStatus_Items",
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
						"from": "QuickFilterByStatus_Value"
					},
					"visible": true
				},
				"parentName": "LeftFilterContainerInner",
				"propertyName": "items",
				"index": 2
			},
			{
				"operation": "insert",
				"name": "QuickFilterByAccount",
				"values": {
					"type": "crt.QuickFilter",
					"filterType": "lookup",
					"config": {
						"caption": "#ResourceString(QuickFilterByAccount_config_caption)#",
						"hint": "",
						"icon": "filter-column-icon",
						"iconPosition": "left-icon",
						"defaultValue": [],
						"entitySchemaName": "Account",
						"recordsFilter": null
					},
					"_filterOptions": {
						"expose": [
							{
								"attribute": "QuickFilterByAccount_Items",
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
						"from": "QuickFilterByAccount_Value"
					},
					"visible": true
				},
				"parentName": "LeftFilterContainerInner",
				"propertyName": "items",
				"index": 3
			},
			{
				"operation": "merge",
				"name": "DataTable",
				"values": {
					"columns": [
						{
							"id": "e1000001-0001-4000-8000-000000000001",
							"code": "PDS_UsrNumber",
							"caption": "#ResourceString(PDS_UsrNumber)#",
							"dataValueType": 27
						},
						{
							"id": "e1000001-0001-4000-8000-000000000002",
							"code": "PDS_UsrAccount",
							"caption": "#ResourceString(PDS_UsrAccount)#",
							"dataValueType": 10,
							"referenceSchemaName": "Account"
						},
						{
							"id": "e1000001-0001-4000-8000-000000000003",
							"code": "PDS_UsrStatus",
							"caption": "#ResourceString(PDS_UsrStatus)#",
							"dataValueType": 10,
							"referenceSchemaName": "UsrContractStatus"
						},
						{
							"id": "e1000001-0001-4000-8000-000000000004",
							"code": "PDS_UsrStartDate",
							"caption": "#ResourceString(PDS_UsrStartDate)#",
							"dataValueType": 8
						},
						{
							"id": "e1000001-0001-4000-8000-000000000005",
							"code": "PDS_UsrEndDate",
							"caption": "#ResourceString(PDS_UsrEndDate)#",
							"dataValueType": 8
						},
						{
							"id": "e1000001-0001-4000-8000-000000000006",
							"code": "PDS_UsrTotalAmount",
							"caption": "#ResourceString(PDS_UsrTotalAmount)#",
							"dataValueType": 5
						},
						{
							"id": "e1000001-0001-4000-8000-000000000007",
							"code": "PDS_UsrOwner",
							"caption": "#ResourceString(PDS_UsrOwner)#",
							"dataValueType": 10,
							"referenceSchemaName": "Contact"
						}
					]
				}
			},
			{
				"operation": "merge",
				"name": "Dashboards",
				"values": {
					"_designOptions": {
						"entitySchemaName": "UsrContract",
						"dependencies": [
							{
								"attributePath": "Id",
								"relationPath": "PDS.Id"
							}
						],
						"filters": []
					}
				}
			}
		]/**SCHEMA_VIEW_CONFIG_DIFF*/,
		viewModelConfigDiff: /**SCHEMA_VIEW_MODEL_CONFIG_DIFF*/[
			{
				"operation": "merge",
				"path": [
					"attributes",
					"Items",
					"modelConfig"
				],
				"values": {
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
							"name": "QuickFilterByStatus_Items",
							"loadOnChange": true
						},
						{
							"name": "QuickFilterByAccount_Items",
							"loadOnChange": true
						}
					]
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
					"entitySchemaName": "UsrContract"
				}
			}
		]/**SCHEMA_MODEL_CONFIG_DIFF*/,
		handlers: /**SCHEMA_HANDLERS*/[
			{
				request: "usr.RunRenewalCheckRequest",
				handler: async (request, next) => {
					const httpClient = new sdk.HttpClientService();
					let message = "Renewal check completed.";
					try {
						const response = await httpClient.post("rest/UsrRenewalService/Run", {});
						if (response && response.body && response.body.message) {
							message = response.body.message;
						} else if (response && response.body && response.body.error) {
							message = response.body.error;
						}
					} catch (err) {
						message = (err && err.error && err.error.error)
							? err.error.error
							: "Unable to run renewal check. Verify your permissions and try again.";
					}
					await sdk.HandlerChainService.instance.process({
						type: "crt.ShowDialogRequest",
						$context: request.$context,
						scopes: [...request.scopes],
						dialogConfig: {
							data: {
								message: message
							}
						}
					});
					return next?.handle(request);
				}
			}
		]/**SCHEMA_HANDLERS*/,
		converters: /**SCHEMA_CONVERTERS*/{}/**SCHEMA_CONVERTERS*/,
		validators: /**SCHEMA_VALIDATORS*/{}/**SCHEMA_VALIDATORS*/
	};
});
