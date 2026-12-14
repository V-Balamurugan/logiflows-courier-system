/**
 * Automated Firebase Realtime Database & Storage Security Rules Verification Suite (Phase 19.4 / 19.16).
 * Execute via: firebase emulators:exec --only database,storage "node --test tests/rules.test.mjs"
 */
import test from 'node:test';
import fs from 'node:fs';
import {
  assertFails,
  assertSucceeds,
  initializeTestEnvironment,
} from '@firebase/rules-unit-testing';
import { get, ref, set } from 'firebase/database';

const projectId = process.env.FIREBASE_PROJECT_ID || 'logflows-73798';
const dbRules = fs.readFileSync(new URL('../database.rules.json', import.meta.url), 'utf8');

let testEnv;

test.before(async () => {
  testEnv = await initializeTestEnvironment({
    projectId,
    database: {
      rules: dbRules,
      host: '127.0.0.1',
      port: 9000,
    },
  });
});

test.after(async () => {
  if (testEnv) {
    await testEnv.cleanup();
  }
});

test('RTDB security rules enforce default-deny, session ACL, tenant isolation, expiry & coordinate bounds', async () => {
  const futureMs = Date.now() + 3600_000;
  const expiredMs = Date.now() - 60_000;

  await testEnv.withSecurityRulesDisabled(async (ctx) => {
    const db = ctx.database();
    await set(ref(db, 'tracking_acl/sess_active'), {
      status: 'ACTIVE',
      expires_at_ms: futureMs,
      readers: { cust_uid_1: true, agent_uid_1: true },
      writers: { agent_uid_1: true },
    });
    await set(ref(db, 'tracking_acl/sess_expired'), {
      status: 'ACTIVE',
      expires_at_ms: expiredMs,
      readers: { cust_uid_1: true },
      writers: { agent_uid_1: true },
    });
    await set(ref(db, 'tracking_acl/sess_revoked'), {
      status: 'ENDED',
      expires_at_ms: futureMs,
      readers: { cust_uid_1: true },
      writers: { agent_uid_1: true },
    });
    await set(ref(db, 'active_tracking/2/sess_active'), {
      latitude: 9.4533,
      longitude: 77.798,
      timestamp_ms: Date.now(),
      status: 'ACTIVE',
    });
  });

  // 1. Unauthenticated read & write denied
  const unauthDb = testEnv.unauthenticatedContext().database();
  await assertFails(get(ref(unauthDb, 'active_tracking/2/sess_active')));
  await assertFails(get(ref(unauthDb, 'tracking_acl/sess_active')));

  // 2. Authorized customer & agent reads succeed cleanly
  const custDb = testEnv.authenticatedContext('cust_uid_1').database();
  await assertSucceeds(get(ref(custDb, 'active_tracking/2/sess_active')));

  // 3. Unauthorized customer / cross-tenant user denied
  const otherCustDb = testEnv.authenticatedContext('cust_uid_other').database();
  await assertFails(get(ref(otherCustDb, 'active_tracking/2/sess_active')));
  const otherOrgAdminDb = testEnv.authenticatedContext('org3_admin', { admin_org_id: '3' }).database();
  await assertFails(get(ref(otherOrgAdminDb, 'active_tracking/2/sess_active')));

  // 4. Same-org admin read succeeds cleanly
  const sameOrgAdminDb = testEnv.authenticatedContext('org2_admin', { admin_org_id: '2' }).database();
  await assertSucceeds(get(ref(sameOrgAdminDb, 'active_tracking/2/sess_active')));

  // 5. Authorized agent writes valid coordinates cleanly; unauthorized / cross-tenant writer rejected
  const agentDb = testEnv.authenticatedContext('agent_uid_1').database();
  await assertSucceeds(
    set(ref(agentDb, 'active_tracking/2/sess_active'), {
      latitude: 9.5872,
      longitude: 77.9514,
      timestamp_ms: Date.now(),
      status: 'ACTIVE',
    }),
  );
  await assertFails(
    set(ref(otherCustDb, 'active_tracking/2/sess_active'), {
      latitude: 9.5872,
      longitude: 77.9514,
      timestamp_ms: Date.now(),
      status: 'ACTIVE',
    }),
  );

  // 6. Invalid out-of-range latitude/longitude rejected by schema validation
  await assertFails(
    set(ref(agentDb, 'active_tracking/2/sess_active'), {
      latitude: 120.0,
      longitude: 77.9514,
      timestamp_ms: Date.now(),
      status: 'ACTIVE',
    }),
  );

  // 7. Expired & ended/revoked sessions reject both reads and writes
  await assertFails(get(ref(custDb, 'active_tracking/2/sess_expired')));
  await assertFails(
    set(ref(agentDb, 'active_tracking/2/sess_expired'), {
      latitude: 9.5,
      longitude: 77.9,
      timestamp_ms: Date.now(),
      status: 'ACTIVE',
    }),
  );
  await assertFails(get(ref(custDb, 'active_tracking/2/sess_revoked')));
});
