export type UserRole = 
  | 'SUPER_ADMIN' 
  | 'ORG_ADMIN' 
  | 'BRANCH_MANAGER' 
  | 'DELIVERY_AGENT' 
  | 'CUSTOMER';

export type ParcelStatus = 
  | 'BOOKED'
  | 'PICKUP_SCHEDULED'
  | 'PICKUP_FAILED'
  | 'PICKED_UP'
  | 'AT_ORIGIN_BRANCH'
  | 'SORTED'
  | 'AT_ORIGIN_HUB'
  | 'IN_TRANSIT'
  | 'AT_DESTINATION_HUB'
  | 'AT_DESTINATION_BRANCH'
  | 'OUT_FOR_DELIVERY'
  | 'DELIVERED'
  | 'DELIVERY_FAILED'
  | 'RETURN_TO_ORIGIN'
  | 'RETURN_IN_TRANSIT'
  | 'RETURNED_TO_SENDER'
  | 'CANCELLED'
  | 'ON_HOLD';

export type ServiceType = 'STANDARD' | 'EXPRESS' | 'SAME_DAY' | 'OVERNIGHT';
export type PaymentStatus = 'PENDING' | 'PAID' | 'REFUNDED';
export type VehicleType =
  | 'BIKE'
  | 'MOTORCYCLE'
  | 'SCOOTER'
  | 'THREE_WHEELER'
  | 'VAN'
  | 'LIGHT_COMMERCIAL'
  | 'MINI_TRUCK'
  | 'MEDIUM_TRUCK'
  | 'TRUCK'
  | 'HEAVY_TRUCK'
  | 'CONTAINER_TRUCK';
export type VehicleStatus = 'AVAILABLE' | 'ASSIGNED' | 'IN_TRANSIT' | 'MAINTENANCE' | 'RETIRED';
export type AssignmentType = 'PICKUP' | 'TRANSFER' | 'LAST_MILE';
export type AssignmentStatus = 'ASSIGNED' | 'IN_PROGRESS' | 'COMPLETED' | 'CANCELLED';
export type ScanType = 
  | 'PICKUP_VERIFICATION' 
  | 'ORIGIN_INWARD' 
  | 'SORTING'
  | 'ORIGIN_HUB_INWARD'
  | 'HUB_OUTWARD' 
  | 'DEST_HUB_INWARD'
  | 'BRANCH_OUTWARD'
  | 'DEST_INWARD' 
  | 'OUT_FOR_DELIVERY' 
  | 'DELIVERY_CONFIRMATION'
  | 'RETURN_SCAN';

export interface LinkedCompanySummary {
  cin: string;
  company_name: string;
  service_category: string;
  demo_city: string;
  pincode: string;
  registered_address: string;
  location_verification: string;
  gps_label: string;
  is_demo: boolean;
}

export interface Organization {
  id: number;
  name: string;
  code: string;
  company_cin?: string | null;
  logistics_company?: LinkedCompanySummary | null;
  contact_email: string;
  contact_phone?: string;
  address?: string;
  is_active: boolean;
  source_type?: string;
  source_reference?: string | null;
  verification_status?: string;
  is_demo?: boolean;
  created_at: string;
  updated_at?: string;
}

export interface User {
  id: number;
  email: string;
  full_name: string;
  phone?: string;
  role: UserRole;
  is_active: boolean;
  email_verified?: boolean;
  auth_provider?: string;
  firebase_email_verified?: boolean;
  firebase_linked_at?: string | null;
  organization_id?: number;
  branch_id?: number;
  employee_code?: string | null;
  designation?: string | null;
  department?: string | null;
  availability_status?: string;
  shift_start?: string | null;
  shift_end?: string | null;
  source_type?: string;
  verification_status?: string;
  is_demo?: boolean;
  customer_profile?: {
    company_name?: string;
    gst_number?: string;
    default_pickup_address?: string;
    default_delivery_address?: string;
  };
  created_at: string;
}

export interface AuthResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
  user_id: number;
  email: string;
  full_name: string;
  role: UserRole;
  organization_id?: number;
  branch_id?: number;
}

export interface Branch {
  id: number;
  organization_id: number;
  branch_code: string;
  branch_name: string;
  is_hub?: boolean;
  hub_type?: string | null;
  parent_hub_id?: number | null;
  parent_hub_name?: string | null;
  manager_id?: number | null;
  manager_name?: string | null;
  handling_capacity_kg?: number | null;
  address: string;
  pincode: string;
  city: string;
  district?: string | null;
  state: string;
  country: string;
  contact_email: string;
  contact_phone: string;
  latitude?: number;
  longitude?: number;
  operating_status: 'ACTIVE' | 'INACTIVE' | 'UNDER_MAINTENANCE';
  is_active: boolean;
  employee_count?: number;
  vehicle_count?: number;
  active_shipment_count?: number;
  connected_branches_count?: number;
  source_type?: string;
  source_reference?: string | null;
  verification_status?: string;
  is_demo?: boolean;
  created_at: string;
}

export interface HubSuggestionItem {
  hub_id: number;
  hub_code: string;
  hub_name: string;
  hub_type?: string | null;
  city: string;
  road_distance_km: number;
  duration_min: number;
  distance_source: string;
  handling_capacity_kg?: number | null;
  connected_branches_count: number;
  score: number;
  reason: string;
}

export interface BranchDetailResponse {
  branch: Branch;
  connected_hub?: Branch | null;
  connected_branches: Branch[];
  employees: {
    id: number;
    employee_code?: string | null;
    full_name: string;
    designation: string;
    role: string;
    availability_status: string;
    is_active: boolean;
    is_demo: boolean;
  }[];
  vehicles: {
    id: number;
    vehicle_number: string;
    vehicle_type: string;
    model?: string | null;
    max_weight_kg: number;
    status: string;
    assigned_employee_id?: number | null;
    is_demo: boolean;
  }[];
  shipments: {
    id: number;
    tracking_number: string;
    delivery_status: string;
    service_type: string;
    direction: string;
    receiver_city: string;
    weight_kg: number;
    is_demo: boolean;
  }[];
  active_transfers: {
    id: number;
    manifest_number: string;
    origin_branch_id: number;
    dest_branch_id: number;
    origin_branch_name?: string | null;
    dest_branch_name?: string | null;
    status: string;
    expected_parcel_count: number;
    total_weight_kg: number;
  }[];
}

export interface Vehicle {
  id: number;
  organization_id: number;
  branch_id?: number;
  branch_name?: string | null;
  vehicle_number: string;
  vehicle_type: VehicleType;
  model?: string;
  max_weight_kg: number;
  max_volume_cbm?: number;
  status: VehicleStatus;
  assigned_employee_id?: number;
  assigned_driver_name?: string | null;
  active_route_id?: number | null;
  active_route_code?: string | null;
  current_latitude?: number | null;
  current_longitude?: number | null;
  last_telemetry_at?: string | null;
  is_active: boolean;
  source_type?: string;
  source_reference?: string | null;
  verification_status?: string;
  is_demo?: boolean;
  created_at: string;
}

export interface TrackingEvent {
  id: number;
  status: ParcelStatus;
  location_name?: string;
  remarks?: string;
  created_at: string;
}

export interface Parcel {
  id: number;
  tracking_number: string;
  customer_id?: number;
  origin_branch_id: number;
  dest_branch_id: number;
  origin_hub_id?: number;
  dest_hub_id?: number;
  company_name?: string;
  company_code?: string;
  origin_branch_name?: string;
  origin_branch_code?: string;
  dest_branch_name?: string;
  dest_branch_code?: string;
  origin_hub_name?: string;
  dest_hub_name?: string;
  sender_name: string;
  sender_phone: string;
  sender_email?: string;
  sender_address: string;
  sender_city: string;
  sender_state: string;
  sender_pincode: string;
  receiver_name: string;
  receiver_phone: string;
  receiver_email?: string;
  receiver_address: string;
  receiver_city: string;
  receiver_state: string;
  receiver_pincode: string;
  weight_kg: number;
  length_cm: number;
  width_cm: number;
  height_cm: number;
  volumetric_weight_kg: number;
  service_type: ServiceType;
  base_charge: number;
  weight_charge: number;
  service_charge: number;
  tax_amount: number;
  total_charge: number;
  payment_status: PaymentStatus;
  payment_method?: string;
  payment_method_preference?: string;
  quotation_id?: number;
  is_cod?: boolean;
  cod_amount?: number;
  cod_service_fee?: number;
  discount_amount?: number;
  cgst_amount?: number;
  sgst_amount?: number;
  igst_amount?: number;
  dispatch_held_for_payment?: boolean;
  delivery_status: ParcelStatus;
  review_status?: string;
  reviewed_by_name?: string;
  reviewed_by_employee_code?: string;
  approved_by_name?: string;
  approved_by_employee_code?: string;
  approved_at?: string;
  review_notes?: string;
  shipment_plan_confirmed?: boolean;
  sorted_by_name?: string;
  sorted_by_employee_code?: string;
  assigned_agent_id?: number;
  assigned_agent_name?: string;
  assigned_agent_employee_code?: string;
  assigned_vehicle_number?: string;
  assigned_vehicle_type?: string;
  current_location?: string;
  qr_code_data?: string;
  notes?: string;
  booking_date: string;
  expected_delivery_date?: string;
  actual_delivery_date?: string;
  cancellation_reason?: string;
  tracking_history?: TrackingEvent[];
}

export interface DeliveryAssignment {
  id: number;
  parcel_id: number;
  employee_id: number;
  vehicle_id?: number;
  assignment_type: AssignmentType;
  assignment_source?: string;
  status: AssignmentStatus;
  notes?: string;
  assigned_at: string;
  completed_at?: string;
  employee_name?: string;
  employee_code?: string;
  employee_availability?: string;
  company_name?: string;
  branch_name?: string;
  branch_code?: string;
  assigned_by_name?: string;
  assigned_by_employee_code?: string;
  workflow_stage?: string;
  accepted_at?: string;
  declined_at?: string;
  decline_reason?: string;
  tracking_number?: string;
  parcel_status?: string;
  vehicle_number?: string;
  vehicle_type?: string;
}

export interface EmployeeSuggestion {
  employee_id: number;
  full_name: string;
  active_assignments: number;
  max_capacity: number;
  workload_utilization_pct: number;
  is_available: boolean;
  score: number;
  explanation: string;
}

export interface OrganizationDashboard {
  organization_id: number;
  organization_name: string;
  total_branches: number;
  active_branches: number;
  total_employees: number;
  active_employees: number;
  total_vehicles: number;
  available_vehicles: number;
  total_parcels: number;
  active_deliveries: number;
  completed_deliveries: number;
}

export interface BranchDashboard {
  branch_id: number;
  branch_name: string;
  branch_code: string;
  is_active: boolean;
  active_parcels_origin: number;
  active_parcels_dest: number;
  total_active_parcels: number;
  active_assignments: number;
  assigned_employees: number;
  assigned_vehicles: number;
}

export interface EmployeeDashboard {
  employee_id: number;
  full_name: string;
  email: string;
  role: string;
  is_active: boolean;
  branch_id?: number;
  active_assignments: number;
  completed_assignments: number;
  total_assigned_parcels: number;
}

export interface EmployeeInviteResponse {
  user_id: number;
  email: string;
  invite_token: string;
  expires_in_hours: number;
  invite_url: string;
}

export interface CustomerProfileUpdate {
  company_name?: string;
  gst_number?: string;
  default_pickup_address?: string;
  default_delivery_address?: string;
}

export interface CustodyChainRecord {
  id: number;
  scan_type: ScanType;
  is_successful: boolean;
  failure_reason?: string;
  scanned_by_id: number;
  scanned_by_name?: string;
  branch_id?: number;
  created_at: string;
  previous_hash?: string;
  record_hash?: string;
  computed_hash?: string;
  verified: boolean;
}

export interface CustodyChainVerification {
  tracking_number: string;
  parcel_id: number;
  total_scans: number;
  is_valid: boolean;
  tamper_detected: boolean;
  chain: CustodyChainRecord[];
}

export interface VehicleSuggestion {
  vehicle_id: number;
  vehicle_number: string;
  vehicle_type: string;
  max_weight_kg: number;
  max_volume_cbm?: number;
  parcel_weight_kg: number;
  weight_utilization_pct: number;
  fits_capacity: boolean;
  score: number;
  explanation: string;
}

export interface DispatchSuggestionsResponse {
  parcel_id: number;
  tracking_number: string;
  parcel_weight_kg: number;
  parcel_volume_cbm: number;
  parcel_status?: string;
  recommended_assignment_type?: AssignmentType;
  active_dispatch_status?: string;
  branch_id: number;
  branch_name: string;
  suggested_employees: EmployeeSuggestion[];
  suggested_vehicles: VehicleSuggestion[];
  summary_recommendation: string;
}

export interface PublicTrackingResponse {
  tracking_number: string;
  status: ParcelStatus;
  company_name?: string;
  origin_branch_name?: string;
  dest_branch_name?: string;
  current_branch_name?: string;
  assigned_agent_name?: string;
  assigned_agent_employee_code?: string;
  origin_city: string;
  destination_city: string;
  booking_date: string;
  expected_delivery_date?: string;
  actual_delivery_date?: string;
  origin_lat?: number;
  origin_lng?: number;
  dest_lat?: number;
  dest_lng?: number;
  current_lat?: number;
  current_lng?: number;
  current_location?: string;
  driver_first_name?: string;
  vehicle_type?: string;
  live_eta_minutes?: number;
  stops_away?: number;
  pod_recipient_name?: string;
  pod_delivered_at?: string;
  pod_signature_url?: string;
  pod_photo_url?: string;
  predicted_delivery_at?: string | null;
  predicted_delivery_window_start?: string | null;
  predicted_delivery_window_end?: string | null;
  prediction_last_updated_at?: string | null;
  prediction_stage_label?: string | null;
  prediction_source?: string | null;
  customer_eta_message?: string | null;
  eta_disclaimer?: string | null;
  milestones: {
    status: ParcelStatus;
    location?: string;
    remarks?: string;
    timestamp: string;
  }[];
}

export type ManifestStatus = 'DRAFT' | 'SEALED' | 'IN_TRANSIT' | 'ARRIVED' | 'RECONCILED' | 'CANCELLED';
export type BagStatus = 'OPEN' | 'SEALED' | 'IN_TRANSIT' | 'RECEIVED' | 'OPENED_AT_DEST';
export type ManifestItemStatus = 'EXPECTED' | 'RECEIVED' | 'MISSING' | 'DAMAGED';
export type DiscrepancyType = 'MISSING' | 'DAMAGED' | 'EXCESS' | 'SEAL_BROKEN';
export type DiscrepancySeverity = 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL';
export type DiscrepancyStatus = 'OPEN' | 'INVESTIGATING' | 'RESOLVED';

export interface BagParcelInfo {
  parcel_id: number;
  tracking_number: string;
  weight_kg: number;
  delivery_status: string;
  is_active: boolean;
  added_at: string;
  debagged_at?: string;
}

export interface ConsolidationBag {
  id: number;
  organization_id: number;
  bag_code: string;
  origin_branch_id: number;
  dest_branch_id: number;
  origin_branch_name?: string;
  dest_branch_name?: string;
  manifest_id?: number;
  seal_number?: string;
  status: BagStatus;
  total_weight_kg: number;
  parcel_count: number;
  notes?: string;
  sealed_at?: string;
  received_at?: string;
  created_at: string;
  parcels: BagParcelInfo[];
}

export interface LinehaulManifestItem {
  id: number;
  parcel_id: number;
  tracking_number: string;
  weight_kg: number;
  bag_id?: number;
  bag_code?: string;
  status: ManifestItemStatus;
  is_active: boolean;
  scanned_out_at?: string;
  scanned_in_at?: string;
  loaded_verified?: boolean;
  loaded_at?: string;
  remarks?: string;
}

export interface TransferDiscrepancy {
  id: number;
  organization_id: number;
  manifest_id: number;
  manifest_number?: string;
  parcel_id?: number;
  tracking_number?: string;
  bag_id?: number;
  discrepancy_type: DiscrepancyType;
  severity: DiscrepancySeverity;
  status: DiscrepancyStatus;
  description: string;
  resolution_notes?: string;
  reported_by_id?: number;
  reported_by_name?: string;
  resolved_by_id?: number;
  reported_at: string;
  resolved_at?: string;
}

export interface LinehaulManifest {
  id: number;
  organization_id: number;
  company_name?: string;
  manifest_number: string;
  origin_branch_id: number;
  dest_branch_id: number;
  origin_branch_name?: string;
  origin_branch_code?: string;
  dest_branch_name?: string;
  dest_branch_code?: string;
  vehicle_id?: number;
  vehicle_number?: string;
  vehicle_type?: string;
  driver_id?: number;
  driver_name?: string;
  driver_employee_code?: string;
  allocated_by_name?: string;
  allocated_by_employee_code?: string;
  driver_accepted_at?: string;
  planned_departure_at?: string;
  loading_completed_at?: string;
  seal_number?: string;
  status: ManifestStatus;
  expected_parcel_count: number;
  received_parcel_count: number;
  total_weight_kg: number;
  notes?: string;
  dispatched_at?: string;
  arrived_at?: string;
  reconciled_at?: string;
  created_at: string;
  items: LinehaulManifestItem[];
  bags: ConsolidationBag[];
  discrepancies: TransferDiscrepancy[];
}

export interface ManifestReconciliationResult {
  manifest: LinehaulManifest;
  received_count: number;
  damaged_count: number;
  missing_count: number;
  excess_count: number;
  discrepancies_created: number;
}

export interface DashboardStats {
  role: string;
  organization_id?: number | null;
  total_parcels: number;
  pending_deliveries: number;
  delivered_parcels: number;
  failed_deliveries: number;
  active_employees: number;
  available_vehicles: number;
  total_branches?: number;
  total_hubs?: number;
  total_vehicles?: number;
  active_routes?: number;
  delivery_success_rate: number;
  status_breakdown: { status: string; count: number }[];
  branch_performance: {
    branch_id: number;
    branch_name: string;
    branch_code: string;
    parcels_handled: number;
    deliveries_completed: number;
  }[];
}

export type RouteStatus = 'PLANNED' | 'DISPATCHED' | 'IN_PROGRESS' | 'COMPLETED' | 'CANCELLED';
export type RouteStopType = 'PICKUP' | 'DELIVERY';
export type RouteStopStatus = 'PENDING' | 'EN_ROUTE' | 'ARRIVED' | 'COMPLETED' | 'SKIPPED' | 'FAILED';
export type RouteObjective = 'FASTEST' | 'SHORTEST' | 'BALANCED' | 'MANUAL';

export interface RouteStopInput {
  parcel_id?: number;
  stop_type: RouteStopType;
  location_name?: string;
  address?: string;
  latitude?: number;
  longitude?: number;
  notes?: string;
}

export interface RoutePreviewStop {
  sequence_order: number;
  parcel_id?: number;
  tracking_number?: string;
  stop_type: RouteStopType;
  location_name: string;
  address?: string;
  latitude: number;
  longitude: number;
  coords_source: string;
  parcel_weight_kg: number;
  distance_from_prev_km: number;
  eta_minutes_from_start: number;
}

export interface RoutePreviewResponse {
  branch_id: number;
  branch_name: string;
  start_latitude: number;
  start_longitude: number;
  vehicle_id?: number;
  vehicle_number?: string;
  vehicle_max_weight_kg?: number;
  total_weight_kg: number;
  utilization_pct?: number;
  capacity_exceeded: boolean;
  objective: RouteObjective;
  return_to_hub: boolean;
  provider_used: string;
  is_fallback: boolean;
  fallback_reason?: string;
  baseline_distance_km: number;
  total_distance_km: number;
  distance_saved_km: number;
  distance_saved_pct: number;
  estimated_duration_min: number;
  geometry_points: [number, number][];
  stops: RoutePreviewStop[];
}

export interface RouteStop {
  id: number;
  route_id: number;
  parcel_id?: number;
  tracking_number?: string;
  receiver_name?: string;
  parcel_weight_kg?: number;
  assignment_id?: number;
  sequence_order: number;
  stop_type: RouteStopType;
  status: RouteStopStatus;
  is_active: boolean;
  location_name: string;
  address?: string;
  latitude: number;
  longitude: number;
  coords_source: string;
  coordinate_source?: string;
  confidence?: number;
  verification_status?: string;
  distance_from_prev_km: number;
  eta_minutes_from_start: number;
  estimated_arrival_at?: string;
  arrived_at?: string;
  completed_at?: string;
  failure_reason?: string;
  notes?: string;
}

export interface DeliveryRoute {
  id: number;
  route_code: string;
  organization_id: number;
  branch_id: number;
  branch_name?: string;
  vehicle_id?: number;
  vehicle_number?: string;
  vehicle_type?: string;
  vehicle_max_weight_kg?: number;
  driver_id?: number;
  driver_name?: string;
  status: RouteStatus;
  is_active_dispatch: boolean;
  optimization_objective: RouteObjective;
  provider_used: string;
  is_fallback: boolean;
  fallback_reason?: string;
  return_to_hub: boolean;
  start_latitude?: number;
  start_longitude?: number;
  total_distance_km: number;
  baseline_distance_km: number;
  distance_saved_km: number;
  distance_saved_pct: number;
  estimated_duration_min: number;
  eta_delay_minutes?: number;
  total_weight_kg: number;
  utilization_pct?: number;
  total_stops: number;
  completed_stops: number;
  geometry_points: [number, number][];
  has_low_confidence_stops?: boolean;
  low_confidence_override_reason?: string;
  current_latitude?: number | null;
  current_longitude?: number | null;
  last_telemetry_at?: string | null;
  eta_source?: string;
  notes?: string;
  version_id: number;
  dispatched_at?: string;
  started_at?: string;
  completed_at?: string;
  cancelled_at?: string;
  created_at: string;
  updated_at?: string;
  stops: RouteStop[];
}

export interface DriverAllocationCandidate {
  driver_id: number;
  driver_name: string;
  employee_code?: string;
  is_eligible: boolean;
  current_active_routes: number;
  current_active_assignments: number;
  shift?: string;
  score: number;
  suitability_reasons: string[];
  blocking_reasons: string[];
}

export interface VehicleAllocationCandidate {
  vehicle_id: number;
  vehicle_number: string;
  vehicle_type: string;
  max_weight_kg: number;
  is_eligible: boolean;
  capacity_utilization_pct?: number;
  status: string;
  score: number;
  suitability_reasons: string[];
  blocking_reasons: string[];
}

export interface RouteAllocationRecommendationResponse {
  route_id: number;
  route_code: string;
  total_weight_kg: number;
  estimated_duration_min: number;
  recommended_drivers: DriverAllocationCandidate[];
  recommended_vehicles: VehicleAllocationCandidate[];
}

export type StopPriority = 'LOW' | 'STANDARD' | 'HIGH' | 'CRITICAL';
export type RouteAlertType = 'OFF_ROUTE' | 'LATE' | 'STOP_OVERDUE' | 'BATTERY_LOW' | 'IDLE_TIMEOUT';
export type AlertSeverity = 'INFO' | 'WARNING' | 'CRITICAL';

export interface RouteAlert {
  id: number;
  route_id: number;
  driver_id?: number;
  alert_type: RouteAlertType;
  severity: AlertSeverity;
  message: string;
  metadata_json?: string;
  is_resolved: boolean;
  resolved_at?: string;
  created_at: string;
}

export interface DriverBreadcrumb {
  latitude: number;
  longitude: number;
  speed_kmh?: number;
  heading?: number;
  accuracy_m?: number;
  recorded_at: string;
}

export interface RouteTrailResponse {
  route_id: number;
  total_points: number;
  breadcrumbs: DriverBreadcrumb[];
}

export interface ProofOfDelivery {
  id: number;
  route_stop_id: number;
  route_id: number;
  parcel_id: number;
  recipient_name: string;
  signature_url?: string;
  photo_url?: string;
  notes?: string;
  otp_verified: boolean;
  delivered_at: string;
}

export interface ProofOfDeliveryCreateRequest {
  recipient_name: string;
  signature_url?: string;
  photo_url?: string;
  notes?: string;
  otp_code?: string;
}

export interface RouteImportStopItem {
  location_name: string;
  address?: string;
  pincode: string;
  latitude?: number;
  longitude?: number;
  priority?: StopPriority;
  service_minutes?: number;
  parcel_id?: number;
  notes?: string;
}

export interface RouteImportStopsRequest {
  branch_id: number;
  stops_data: RouteImportStopItem[];
}

export interface RouteImportStopsResponse {
  total_submitted: number;
  valid_stops_count: number;
  geocoded_count: number;
  rejected_count: number;
  stops: RouteStopInput[];
  rejection_errors: string[];
}

export interface RouteAutoAssignRequest {
  branch_id: number;
  parcel_ids: number[];
  vehicle_ids?: number[];
  objective?: RouteObjective;
  return_to_hub?: boolean;
  time_limit_seconds?: number;
}

export interface AutoAssignedRoutePlan {
  vehicle_id?: number;
  vehicle_number?: string;
  total_distance_km: number;
  total_duration_min: number;
  total_weight_kg: number;
  parcel_ids: number[];
  stops_count: number;
  created_route_id?: number;
  created_route_code?: string;
}

export interface RouteAutoAssignResponse {
  branch_id: number;
  total_parcels: number;
  assigned_parcels: number;
  unassigned_parcels: number;
  unassigned_parcel_ids: number[];
  solver_status: string;
  solve_time_ms: number;
  total_distance_km: number;
  total_estimated_duration_min: number;
  routes: AutoAssignedRoutePlan[];
}

export interface StreamTokenResponse {
  token: string;
  expires_at: string;
  stream_url: string;
}

export interface LogisticsCompany {
  id: number;
  cin: string;
  company_name: string;
  service_category: string;
  cin_activity_code: string;
  registration_date: string;
  registered_address: string;
  normalized_address?: string | null;
  pincode: string;
  is_valid_pincode?: boolean;
  state: string;
  district?: string | null;
  status: string;
  roc: string;
  authorized_capital_inr: number;
  paidup_capital_inr: number;
  data_source: string;
  classification_method: string;
  location_verification: string;
  demo_city: string;
  latitude: number;
  longitude: number;
  resolved_latitude?: number | null;
  resolved_longitude?: number | null;
  effective_latitude: number;
  effective_longitude: number;
  operational_label?: string | null;
  coordinate_source?: string;
  verification_status?: string;
  geocoding_confidence?: number;
  last_verified_at?: string | null;
  duplicate_coord_group_size?: number;
  validation_issues?: string[];
  gps_accuracy: string;
  gps_is_synthetic: boolean;
  gps_method: string;
  is_demo: boolean;
  is_fallback_location: boolean;
  gps_label: string;
}

export interface CityClusterGroup {
  city: string;
  district?: string | null;
  latitude: number;
  longitude: number;
  company_count: number;
  verified_count: number;
  approximate_count: number;
  unverified_count: number;
  sample_company_name: string;
  sample_cin: string;
}

export interface CompanyVerifyLocationRequest {
  latitude: number;
  longitude: number;
  operational_label?: string;
  verification_status?: 'VERIFIED' | 'APPROXIMATE' | 'UNVERIFIED' | 'FAILED';
  coordinate_source?: string;
  confidence?: number;
}

export interface PaginatedCompaniesResponse {
  items: LogisticsCompany[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface CityCountItem {
  city: string;
  count: number;
  fallback_count: number;
}

export interface CategoryCountItem {
  category: string;
  count: number;
}

export interface TamilNaduStatsResponse {
  total_companies: number;
  active_companies: number;
  demo_gps_count: number;
  verified_gps_count: number;
  fallback_location_count: number;
  address_matched_count: number;
  unique_coordinate_hubs: number;
  cities_count: number;
  bounds: {
    min_lat: number;
    max_lat: number;
    min_lng: number;
    max_lng: number;
    center_lat: number;
    center_lng: number;
  };
  cities: CityCountItem[];
  categories: CategoryCountItem[];
}

export interface NearestCompanyItem {
  company: LogisticsCompany;
  distance_km: number;
  estimated_road_km: number;
}

export interface NearestCompaniesResponse {
  origin_latitude: number;
  origin_longitude: number;
  origin_company_id?: number | null;
  excluded_fallback: boolean;
  total_candidates_evaluated: number;
  results: NearestCompanyItem[];
}

export interface RouteStep {
  instruction: string;
  maneuver_type: string;
  maneuver_modifier?: string | null;
  road_name: string;
  distance_m: number;
  duration_s: number;
  location?: number[] | null;
}

export interface AlternativeRouteResult {
  route_index: number;
  distance_m: number;
  duration_s: number;
  geometry: number[][];
  road_names: string[];
  steps: RouteStep[];
  label: string;
}

export interface MultiStopComparison {
  original_stop_order: number[];
  optimized_stop_order: number[];
  original_distance_km: number;
  optimized_distance_km: number;
  distance_saved_km: number;
  original_duration_min: number;
  optimized_duration_min: number;
  time_saved_min: number;
  fuel_saved_liters?: number;
  cost_saved_inr?: number;
  optimization_runtime_ms: number;
  matrix_source: string;
}

export interface CompanyRouteRequest {
  source_company_id: number;
  destination_company_id: number;
  waypoint_company_ids?: number[];
  vehicle_type: VehicleType;
  objective?: 'FASTEST' | 'SHORTEST' | 'SHORTEST_DISTANCE' | 'BALANCED';
  provider?: 'osrm' | 'openrouteservice' | 'local';
  allow_fallback_simulation?: boolean;
  strict_tamil_nadu?: boolean;
  optimize_waypoints?: boolean;
}

export interface CostBreakdown {
  vehicle_type: VehicleType;
  base_dispatch_inr: number;
  distance_charge_inr: number;
  per_km_rate_inr: number;
  estimated_toll_inr: number;
  fuel_surcharge_inr: number;
  total_cost_inr: number;
  currency: string;
}

export interface CompanyRouteStop {
  sequence: number;
  role: string;
  company: LogisticsCompany;
}

export interface CompanyRouteResponse {
  source_company: LogisticsCompany;
  destination_company: LogisticsCompany;
  ordered_stops: CompanyRouteStop[];
  distance_km: number;
  estimated_travel_time_min: number;
  cost_breakdown: CostBreakdown;
  provider_used: string;
  distance_basis: string;
  objective_used?: string;
  fallback_used: boolean;
  fallback_reason?: string | null;
  uses_fallback_locations: boolean;
  is_demo_coordinates: boolean;
  tamil_nadu_compliant?: boolean;
  geometry: number[][];
  geometry_is_straight_line_estimate: boolean;
  steps?: RouteStep[];
  alternatives?: AlternativeRouteResult[];
  comparison?: MultiStopComparison | null;
  algorithm_notes?: string | null;
  warnings: string[];
}

export interface GoogleDirectionsWaypointInput {
  latitude: number;
  longitude: number;
  label: string;
  address?: string;
}

export interface GoogleDirectionsAlternative {
  route_index: number;
  alternative_id: string;
  label: string;
  is_selected: boolean;
  is_fastest?: boolean;
  is_shortest?: boolean;
  delta_duration_min?: number;
  delta_distance_km?: number;
  delta_badge?: string;
  eta_arrival_iso?: string;
  stroke_color: string;
  distance_km: number;
  duration_min: number;
  estimated_fuel_liters: number;
  estimated_fuel_cost_inr: number;
  road_names: string[];
  steps: RouteStep[];
  geometry: number[][];
  live_traffic_aware: boolean;
  traffic_note?: string;
}

export interface GoogleDirectionsOrderedStop {
  sequence: number;
  original_index: number;
  role: 'ORIGIN' | 'STOP' | 'DESTINATION';
  label: string;
  address?: string | null;
  latitude: number;
  longitude: number;
  distance_from_prev_km: number;
  duration_from_prev_min: number;
  cumulative_eta_min: number;
}

export interface GoogleDirectionsResponse {
  ordered_stops: GoogleDirectionsOrderedStop[];
  comparison: {
    original_stop_order: number[];
    optimized_stop_order: number[];
    reordered: boolean;
    original_distance_km: number;
    optimized_distance_km: number;
    distance_saved_km: number;
    original_duration_min: number;
    optimized_duration_min: number;
    time_saved_min: number;
    fuel_saved_liters: number;
    cost_saved_inr: number;
    matrix_source: string;
    optimization_runtime_ms: number;
  };
  alternatives_count: number;
  selected_alternative_id: string | null;
  provider_used: string;
  fallback_used: boolean;
  fallback_reason?: string | null;
  traffic_available: boolean;
  traffic_mode: string;
  boundary_policy_enforced: boolean;
  allowed_districts: string[];
  boundary_violation_detected: boolean;
  boundary_note?: string | null;
  alternatives: GoogleDirectionsAlternative[];
}

export interface RouteRevision {
  id: number;
  route_id: number;
  revision_number: number;
  previous_geometry?: string | null;
  updated_geometry?: string | null;
  recalculation_reason: string;
  trigger_source: string;
  previous_distance_km: number;
  updated_distance_km: number;
  previous_eta_min: number;
  updated_eta_min: number;
  created_at: string;
}

export interface RouteETAResponse {
  route_id: number;
  route_code: string;
  original_eta_utc?: string | null;
  current_eta_utc?: string | null;
  original_eta_ist?: string | null;
  current_eta_ist?: string | null;
  remaining_distance_km: number;
  remaining_duration_min: number;
  distance_travelled_km: number;
  eta_delay_minutes: number;
  eta_source: string;
  calculated_at_utc?: string | null;
  calculated_at_ist?: string | null;
}

export interface RouteHistoryDetailResponse {
  route_id: number;
  route_code: string;
  status: RouteStatus;
  total_distance_km: number;
  baseline_distance_km: number;
  distance_saved_km: number;
  estimated_duration_min: number;
  actual_duration_min?: number | null;
  completed_stops: number;
  total_stops: number;
  started_at?: string | null;
  completed_at?: string | null;
  revisions: RouteRevision[];
  telemetry_points_count: number;
}

export interface SimulateDispatchRequest {
  source_company_id: number;
  destination_company_id: number;
  waypoint_company_ids?: number[];
  vehicle_type: VehicleType;
  cargo_weight_kg?: number;
  provider?: 'osrm' | 'openrouteservice' | 'local';
  allow_fallback_simulation?: boolean;
  steps?: number;
}

export interface AllocatedVehiclePreview {
  vehicle_id?: number | null;
  vehicle_number: string;
  vehicle_type: VehicleType;
  model: string;
  max_weight_kg: number;
  capacity_utilization_pct: number;
  allocation_source: string;
  is_simulated_allocation: boolean;
}

export interface SimulatedCheckpoint {
  step_index: number;
  progress_pct: number;
  latitude: number;
  longitude: number;
  status: string;
  location_label: string;
  distance_covered_km: number;
  eta_remaining_min: number;
  is_live_gps: boolean;
}

export interface SimulateDispatchResponse {
  simulation_id: string;
  is_simulation: boolean;
  telemetry_source: string;
  position_disclaimer: string;
  allocated_vehicle: AllocatedVehiclePreview;
  route: CompanyRouteResponse;
  checkpoints: SimulatedCheckpoint[];
}

export interface EligibleAgentOption {
  employee_id: number;
  full_name: string;
  employee_code?: string;
  display_label: string;
  email?: string;
  role?: string;
  organization_id: number;
  company_name?: string;
  branch_id?: number;
  branch_name?: string;
  branch_code?: string;
  city?: string;
  district?: string;
  availability_status: string;
  gps_status?: string;
  active_workload: number;
  vehicle_id?: number;
  vehicle_number?: string;
  vehicle_type?: string;
  distance_to_sender_km?: number;
  est_duration_min?: number;
  ml_predicted_pickup_eta_min?: number;
  ml_predicted_service_duration_min?: number;
  ml_recommendation_score?: number;
  recommendation_reasons?: string[];
}

export interface OperationsCenterResponse {
  counts: {
    pending_review: number;
    awaiting_pickup_assignment: number;
    pickup_declined: number;
    awaiting_origin_receiving: number;
    awaiting_sorting: number;
    awaiting_vehicle_allocation: number;
    awaiting_loading: number;
    in_transit_manifests: number;
    awaiting_dest_receiving: number;
    awaiting_last_mile_assignment: number;
    awaiting_receiver_confirmation: number;
    open_exceptions: number;
  };
  queues: Record<string, any[]>;
}

export type MLRiskLevel = 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL' | 'NO_SLA';

export interface MLStageEstimate {
  stage_name: string;
  stage_order: number;
  is_completed: boolean;
  is_skipped: boolean;
  predicted_duration_seconds: number;
  predicted_duration_minutes: number;
  model_version: string;
  prediction_source: string;
  notes?: string | null;
}

export interface MLExplanationFactor {
  factor: string;
  label: string;
  impact_direction: string;
  magnitude: number;
  detail: string;
}

export interface MLShipmentPrediction {
  id?: number;
  tracking_number: string;
  parcel_id: number;
  organization_id: number;
  shipment_stage: string;
  predicted_duration_seconds: number;
  predicted_duration_minutes: number;
  predicted_delivery_at?: string | null;
  uncertainty_low_at?: string | null;
  uncertainty_high_at?: string | null;
  uncertainty_method: string;
  confidence_level: number;
  delay_probability?: number | null;
  risk_level: MLRiskLevel;
  has_promised_deadline: boolean;
  model_version: string;
  prediction_source: string;
  is_fallback: boolean;
  fallback_reason?: string | null;
  trigger_event: string;
  customer_message: string;
  explanation_factors: MLExplanationFactor[];
  recommended_action?: string | null;
  global_feature_importance?: Array<{ feature: string; importance_mae_seconds?: number; importance_score?: number }>;
  disclaimer: string;
  inference_latency_ms: number;
  predicted_at: string;
  actual_delivery_at?: string | null;
  actual_duration_seconds?: number | null;
  absolute_error_seconds?: number | null;
  was_delayed_actual?: boolean | null;
  stages: MLStageEstimate[];
}

export interface MLModelRegistryItem {
  id: number;
  model_name: string;
  model_version: string;
  task_type: string;
  scope_organization_id?: number | null;
  algorithm: string;
  data_source: string;
  is_synthetic: boolean;
  training_record_count: number;
  feature_schema_version: string;
  evaluation_metrics: Record<string, any>;
  baseline_comparison: Record<string, any>;
  residual_quantiles?: Record<string, number> | null;
  global_importance: Array<Record<string, any>>;
  artifact_checksum_sha256?: string | null;
  status: string;
  is_active: boolean;
  beats_baseline: boolean;
  activation_timestamp?: string | null;
  deactivation_reason?: string | null;
  created_at?: string | null;
}

export interface MLTrainingRun {
  id: number;
  run_code: string;
  organization_id?: number | null;
  task_type: string;
  status: string;
  data_source: string;
  is_synthetic: boolean;
  random_seed: number;
  train_count: number;
  val_count: number;
  test_count: number;
  algorithms_compared: Record<string, any>;
  comparison_summary: Record<string, any>;
  selected_model_id?: number | null;
  error_message?: string | null;
  duration_seconds?: number | null;
  completed_at?: string | null;
  created_at?: string | null;
}

export interface MLDelayRiskItem {
  parcel_id: number;
  tracking_number: string;
  delivery_status: string;
  shipment_stage: string;
  service_type: string;
  sender_city: string;
  receiver_city: string;
  sender_district?: string | null;
  receiver_district?: string | null;
  origin_branch_name?: string | null;
  dest_branch_name?: string | null;
  predicted_delivery_at?: string | null;
  predicted_duration_minutes: number;
  delay_probability?: number | null;
  risk_level: MLRiskLevel;
  prediction_source: string;
  explanation_factors: MLExplanationFactor[];
  recommended_action?: string | null;
}

export interface MLStatusResponse {
  ml_enabled: boolean;
  training_enabled: boolean;
  synthetic_training_allowed: boolean;
  manual_workflow_mode: boolean;
  feature_schema_version: string;
  active_models: Record<string, MLModelRegistryItem | null>;
  dataset_inventory: Record<string, any>;
  recent_monitoring?: Record<string, any> | null;
  risk_thresholds: Record<string, number>;
}
