using System;
using System.Net;
using System.Security;
using System.ServiceModel;
using System.ServiceModel.Activation;
using System.ServiceModel.Web;
using Terrasoft.Core.DB;
using Terrasoft.Core.Entities;
using Terrasoft.Web.Common;
using Terrasoft.Web.Common.ServiceRouting;

/// <summary>
/// Shows how a configuration service refuses a business operation with the right HTTP status and a JSON reason
/// (403 not allowed for this role, 404 no record, 409 the state forbids it, 422 bad input) instead of letting
/// an exception become HTTP 500. The platform itself answers 500 for a write refused by object rights over
/// OData and DataService (facts P-3.21), so a service of yours is the one place where a client can get a
/// status it can act on: a 500 here is a defect, never a business answer.
///
/// HOW. Use BodyStyle = Bare (a Wrapped body would hide the reason under "<Method>Result"), return one DTO
/// with an "error" member, and set WebOperationContext.Current.OutgoingResponse.StatusCode before returning it.
/// The body of every refusal is { "error": "<reason a person can read>" }; the success body has no "error".
///
/// ORDER OF THE CHECKS. 422 bad input first (nothing is read), then 403 the role or the object right, then
/// 404 no record, then 409 the state. A caller who may not use the service must learn nothing about records, so
/// 403 comes before 404 and 409.
///
/// HOW THE ROLE IS CHECKED, before any write:
///   - a system operation: UserConnection.DBSecurityEngine.GetCanExecuteOperation("<Code>") - one SysAdminOperation
///     row granted to roles (data.py sysop writes the binding);
///   - the object's operation right of the current user: GetIsEntitySchemaOperationAllowed(schema, CanEdit) - the
///     right the platform would check on Save, asked early so the answer is a 403 with your text;
///   - a role by name: a SysUserInRole ESQ on UserConnection.CurrentUser.Id (an object right or an operation is
///     better, a role name changes more often than a right).
/// When the platform refuses first (a Save on an object without the right), it throws a SecurityException whose
/// message is the P-3.18 text ("Insufficient permissions to edit record in object ..."); catch it and turn it
/// into the same 403 so the client sees one shape. The operation rights are cached in Redis: a grant changed
/// by SQL is not a proof until the cache is cleared (P-3.23); change grants through bindings or the admin API.
/// </summary>
namespace Terrasoft.Configuration
{

    public class UsrRefusalRequest
    {
        public Guid RecordId { get; set; }
        public string Reason { get; set; }
    }

    public class UsrRefusalResult
    {
        public string Error { get; set; }
        public Guid RecordId { get; set; }
    }

    [DefaultServiceRoute]
    [ServiceContract]
    [AspNetCompatibilityRequirements(RequirementsMode = AspNetCompatibilityRequirementsMode.Required)]
    public class UsrMyRefusalService : BaseService
    {
        private const string EntityName = "UsrMyEntity";
        private static readonly Guid ClosedStatusId = new Guid("5d2a1c3e-0000-4000-8000-000000000001");

        /// <summary>
        /// POST /0/rest/UsrMyRefusalService/Close  Body: { "RecordId": "...", "Reason": "..." }
        /// 200 closed, 403 not allowed, 404 no record, 409 already closed, 422 reason missing.
        /// </summary>
        [OperationContract]
        [WebInvoke(Method = "POST", BodyStyle = WebMessageBodyStyle.Bare,
            RequestFormat = WebMessageFormat.Json, ResponseFormat = WebMessageFormat.Json)]
        public UsrRefusalResult Close(UsrRefusalRequest request) {
            if (request == null || request.RecordId == Guid.Empty || string.IsNullOrWhiteSpace(request.Reason)) {
                return Refuse(422, "RecordId and Reason are required.");
            }
            var security = UserConnection.DBSecurityEngine;
            if (!security.GetIsEntitySchemaOperationAllowed(EntityName, SchemaOperationRightLevels.CanEdit)) {
                return Refuse(403, "The current user may not edit " + EntityName + ".");
            }
            var schema = UserConnection.EntitySchemaManager.GetInstanceByName(EntityName);
            var entity = schema.CreateEntity(UserConnection);
            if (!entity.FetchFromDB(request.RecordId)) {
                return Refuse(404, "The record does not exist or is not visible to the current user.");
            }
            if (entity.GetTypedColumnValue<Guid>("UsrStatusId") == ClosedStatusId) {
                return Refuse(409, "The record is already closed.");
            }
            entity.SetColumnValue("UsrClosedReason", request.Reason);
            try {
                entity.Save();
            } catch (SecurityException e) {
                return Refuse(403, e.Message);
            }
            return new UsrRefusalResult { RecordId = request.RecordId };
        }

        /// <summary>The status goes on the response, the reason goes into the body; both before the return.</summary>
        private static UsrRefusalResult Refuse(int status, string reason) {
            WebOperationContext.Current.OutgoingResponse.StatusCode = (HttpStatusCode)status;
            return new UsrRefusalResult { Error = reason };
        }
    }
}
