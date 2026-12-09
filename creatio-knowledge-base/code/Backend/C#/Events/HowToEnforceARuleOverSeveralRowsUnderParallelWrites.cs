using System;
using System.Data;
using System.Runtime.CompilerServices;
using Terrasoft.Common;
using Terrasoft.Core;
using Terrasoft.Core.DB;
using Terrasoft.Core.Entities;
using Terrasoft.Core.Entities.Events;

/// <summary>
/// Demonstrates how to keep a rule over several rows true under parallel writes: "the sum of the lines stays within the
/// parent's ceiling", "one open draft per parent". A listener that reads the lines, checks and lets the insert go on is
/// right for one user and wrong for twenty: every writer reads the same old sum and all of them pass.
/// The trap: `Entity.Save` does not open a transaction for an insert or an update (only a delete runs in one), and
/// neither does an OData insert or a single DataService InsertQuery, so a lock taken by its own statement in OnSaving -
/// `pg_advisory_xact_lock` or `select ... for update` on the parent - ends with that statement and guards nothing.
/// Pick one of three patterns:
/// 1. An advisory lock keyed by the parent, held by a transaction the listener opens in OnInserting and commits in
///    OnInserted (rolls back on SaveError); the insert runs on the same DBExecutor, so it is inside. Writers of one
///    parent queue behind each other, other parents do not wait. Use it for a sum, a count, a range overlap.
/// 2. A unique partial index as the rule (one open draft per parent), shipped as a package SQL script; the database
///    refuses the second row whatever the call path (OData, page, process, import), and the listener turns the
///    duplicate-key error (DbOperationException naming the index) into the business refusal. Free at run time;
///    only for "at most one row of this kind".
/// 3. A re-check after the insert committed: re-read the sum in OnInserted and delete the row just written when it
///    went over. No lock, no transaction; a burst may refuse more writers than needed and readers can see the sum over
///    the ceiling for a moment. A re-check inside the same READ COMMITTED transaction is wrong: a parallel writer's
///    uncommitted line is invisible to it, so all of them pass.
/// MSSQL: the lock of pattern 1 is `exec sp_getapplock @Resource = N'UsrMyEntity:<id>', @LockMode = 'Exclusive',
/// @LockOwner = 'Transaction'` in the same place; the index of pattern 2 is a filtered index (`where [UsrStatusId] = ...`).
/// UsrMyEntity (UsrCeiling) and UsrMyDetailEntity (UsrMyEntity lookup, UsrAmount, UsrStatus lookup) are placeholders.
/// </summary>
namespace Terrasoft.Configuration {

    public static class UsrMyEntityLines {

        public const string CeilingMessage = "The lines exceed the ceiling of the record";

        // The sum of the lines of a parent, read on the executor the caller holds (so inside its transaction).
        public static decimal Sum(UserConnection userConnection, DBExecutor dbExecutor, Guid parentId) {
            var select = (Select)new Select(userConnection)
                .Column(Func.Sum("UsrAmount"))
                .From("UsrMyDetailEntity")
                .Where("UsrMyEntityId").IsEqual(Column.Parameter(parentId));
            object sum = select.ExecuteScalar<object>(dbExecutor);
            return sum == null || sum is DBNull ? 0m : Convert.ToDecimal(sum);
        }

        public static decimal Ceiling(UserConnection userConnection, DBExecutor dbExecutor, Guid parentId) {
            var select = (Select)new Select(userConnection)
                .Column("UsrCeiling")
                .From("UsrMyEntity")
                .Where("Id").IsEqual(Column.Parameter(parentId));
            return select.ExecuteScalar<decimal>(dbExecutor);
        }

        // Held until the transaction of dbExecutor ends; a Guid in the text is safe, a string from a user is not.
        public static void LockParent(UserConnection userConnection, DBExecutor dbExecutor, Guid parentId) {
            new CustomQuery(userConnection, "select pg_advisory_xact_lock(hashtext('UsrMyEntity:" + parentId + "'))")
                .Execute(dbExecutor);
        }
    }

    // 1. The advisory lock in the listener's own transaction.
    [EntityEventListener(SchemaName = "UsrMyDetailEntity")]
    public class UsrMyDetailEntityCeilingListener : BaseEntityEventListener {

        // The executor whose transaction this listener opened, per entity, from OnInserting to OnInserted or SaveError.
        private static readonly ConditionalWeakTable<Entity, DBExecutor> OwnTransactions =
            new ConditionalWeakTable<Entity, DBExecutor>();

        public override void OnInserting(object sender, EntityBeforeEventArgs e) {
            base.OnInserting(sender, e);
            var entity = (Entity)sender;
            UserConnection userConnection = entity.UserConnection;
            Guid parentId = entity.GetTypedColumnValue<Guid>("UsrMyEntityId");
            decimal amount = entity.GetTypedColumnValue<decimal>("UsrAmount");
            // EnsureDBConnection returns the UserConnection's one executor, the one the insert itself uses next.
            DBExecutor dbExecutor = userConnection.EnsureDBConnection();
            // A caller that already holds a transaction (a service, a process) keeps it: the lock lives until it commits.
            bool own = dbExecutor.TransactionDepth == 0;
            if (own) {
                dbExecutor.StartTransaction();
            }
            try {
                UsrMyEntityLines.LockParent(userConnection, dbExecutor, parentId);
                if (UsrMyEntityLines.Sum(userConnection, dbExecutor, parentId) + amount
                        > UsrMyEntityLines.Ceiling(userConnection, dbExecutor, parentId)) {
                    throw new InvalidOperationException(UsrMyEntityLines.CeilingMessage);
                }
            } catch {
                if (own) {
                    dbExecutor.RollbackTransaction();
                }
                dbExecutor.Dispose();
                throw;
            }
            if (!own) {
                dbExecutor.Dispose();
                return;
            }
            OwnTransactions.Add(entity, dbExecutor);
            entity.SaveError += RollbackOwnTransaction;
        }

        public override void OnInserted(object sender, EntityAfterEventArgs e) {
            base.OnInserted(sender, e);
            var entity = (Entity)sender;
            if (!OwnTransactions.TryGetValue(entity, out DBExecutor dbExecutor)) {
                return;
            }
            OwnTransactions.Remove(entity);
            try {
                dbExecutor.CommitTransaction();
            } finally {
                dbExecutor.Dispose();
            }
        }

        // The insert failed after OnInserting: give the connection back without the half-done transaction.
        private static void RollbackOwnTransaction(object sender, EntitySaveErrorEventArgs e) {
            var entity = (Entity)sender;
            if (OwnTransactions.TryGetValue(entity, out DBExecutor dbExecutor)) {
                OwnTransactions.Remove(entity);
                dbExecutor.RollbackTransaction();
                dbExecutor.Dispose();
            }
        }
    }

    // 1b. The same rule where the code saves the line itself (a service, a script task): one transaction around all.
    public static class UsrMyDetailEntitySaver {

        public static void SaveWithinCeiling(UserConnection userConnection, Entity line) {
            Guid parentId = line.GetTypedColumnValue<Guid>("UsrMyEntityId");
            using (DBExecutor dbExecutor = userConnection.EnsureDBConnection()) {
                dbExecutor.StartTransaction();
                try {
                    UsrMyEntityLines.LockParent(userConnection, dbExecutor, parentId);
                    if (UsrMyEntityLines.Sum(userConnection, dbExecutor, parentId) + line.GetTypedColumnValue<decimal>("UsrAmount")
                            > UsrMyEntityLines.Ceiling(userConnection, dbExecutor, parentId)) {
                        throw new InvalidOperationException(UsrMyEntityLines.CeilingMessage);
                    }
                    line.Save();
                    dbExecutor.CommitTransaction();
                } catch {
                    dbExecutor.RollbackTransaction();
                    throw;
                }
            }
        }
    }

    // 2. One open draft per parent: the index is the rule. The package SQL script (PostgreSQL, after package):
    //    create unique index if not exists "IUsrMyDetailEntityOneDraft" on "UsrMyDetailEntity" ("UsrMyEntityId")
    //        where "UsrStatusId" = '5d2a1c3e-0000-4000-8000-000000000001';
    [EntityEventListener(SchemaName = "UsrMyDetailEntity")]
    public class UsrMyDetailEntityOneDraftListener : BaseEntityEventListener {

        public const string OneDraftIndex = "IUsrMyDetailEntityOneDraft";
        public const string OneDraftMessage = "The record already has an open draft";

        public override void OnSaving(object sender, EntityBeforeEventArgs e) {
            base.OnSaving(sender, e);
            ((Entity)sender).SaveError += TranslateDuplicateKey;
        }

        // Throwing here replaces the database text with the business refusal; the save stays refused either way.
        private static void TranslateDuplicateKey(object sender, EntitySaveErrorEventArgs e) {
            if (e.Exception is DbOperationException && e.Exception.Message.Contains(OneDraftIndex)) {
                throw new InvalidOperationException(OneDraftMessage, e.Exception);
            }
        }
    }

    // 3. The re-check after the insert committed, with no lock: undo the own row when the sum went over.
    [EntityEventListener(SchemaName = "UsrMyDetailEntity")]
    public class UsrMyDetailEntityRecheckListener : BaseEntityEventListener {

        public override void OnInserted(object sender, EntityAfterEventArgs e) {
            base.OnInserted(sender, e);
            var entity = (Entity)sender;
            UserConnection userConnection = entity.UserConnection;
            Guid parentId = entity.GetTypedColumnValue<Guid>("UsrMyEntityId");
            using (DBExecutor dbExecutor = userConnection.EnsureDBConnection()) {
                if (UsrMyEntityLines.Sum(userConnection, dbExecutor, parentId)
                        <= UsrMyEntityLines.Ceiling(userConnection, dbExecutor, parentId)) {
                    return;
                }
                new Delete(userConnection).From("UsrMyDetailEntity")
                    .Where("Id").IsEqual(Column.Parameter(entity.PrimaryColumnValue))
                    .Execute(dbExecutor);
            }
            throw new InvalidOperationException(UsrMyEntityLines.CeilingMessage);
        }
    }
}
