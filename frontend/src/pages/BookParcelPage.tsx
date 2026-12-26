import React, { useState, useEffect, useCallback } from 'react';
import { useNavigate, Link } from 'react-router-dom';
import {
  ArrowRight,
  Building2,
  Calculator,
  CheckCircle2,
  LocateFixed,
  MapPin,
  Search,
  Sparkles,
  Truck,
  AlertCircle,
} from 'lucide-react';
import {
  bookingApi,
  branchApi,
  ecosystemApi,
  financeApi,
  geographyApi,
  locationApi,
  parcelApi,
  routeApi,
  serviceAreaApi,
} from '../api';
import { regionsApi } from '../api/regions';
import { addressBookApi } from '../api/phase20';
import { AlternativeRouteResult, Branch } from '../types';
import { PageHeader } from '../design-system/layouts/PageHeader';
import { TamilNaduMap } from '../components/TamilNaduMap';

export const BookParcelPage: React.FC = () => {
  const navigate = useNavigate();
  const [branches, setBranches] = useState<Branch[]>([]);
  const [districts, setDistricts] = useState<Array<{ district: string; latitude: number; longitude: number }>>([]);
  const [boundaryGeoJson, setBoundaryGeoJson] = useState<any>(null);
  const [loading, setLoading] = useState(false);
  const [quote, setQuote] = useState<any>(null);
  const [persistentQuotation, setPersistentQuotation] = useState<any>(null);
  const [error, setError] = useState('');

  // Doorstep Map Pin & Nearest Branch Auto-Select state
  const [autoBranchSelect, setAutoBranchSelect] = useState(true);
  const [pinMode, setPinMode] = useState<'PICKUP' | 'DROP'>('PICKUP');
  const [pickupCoords, setPickupCoords] = useState<{ lat: number; lng: number } | null>({ lat: 9.9219, lng: 78.1449 });
  const [dropCoords, setDropCoords] = useState<{ lat: number; lng: number } | null>({ lat: 12.9791, lng: 80.2185 });
  const [pinWarning, setPinWarning] = useState<string | null>(null);
  const [locationConfirmed, setLocationConfirmed] = useState(true);
  const [nearestBranchInfo, setNearestBranchInfo] = useState<any>(null);
  const [previewAlternatives, setPreviewAlternatives] = useState<AlternativeRouteResult[]>([]);
  const [selectedAltIdx, setSelectedAltIdx] = useState(0);
  const [recommendations, setRecommendations] = useState<any[]>([]);
  const [recPreference, setRecPreference] = useState<'FASTEST' | 'LOWEST_PRICE'>('FASTEST');
  const [recLoading, setRecLoading] = useState(false);
  const [recError, setRecError] = useState<string | null>(null);
  const [selectedRecOrgId, setSelectedRecOrgId] = useState<number | null>(null);
  const [savedAddresses, setSavedAddresses] = useState<any[]>([]);

  const [formData, setFormData] = useState({
    origin_branch_id: '',
    dest_branch_id: '',
    sender_name: '',
    sender_phone: '',
    sender_email: '',
    sender_address: '',
    sender_city: 'Madurai',
    sender_district: 'Madurai',
    sender_state: 'Tamil Nadu',
    sender_pincode: '625020',
    receiver_name: '',
    receiver_phone: '',
    receiver_email: '',
    receiver_address: '',
    receiver_city: 'Chennai',
    receiver_district: 'Chennai',
    receiver_state: 'Tamil Nadu',
    receiver_pincode: '600042',
    weight_kg: '2.0',
    length_cm: '25',
    width_cm: '20',
    height_cm: '15',
    service_type: 'EXPRESS',
    payment_method_preference: 'UPI',
    is_cod: false,
    cod_amount: '0',
    pickup_window_start: '',
    pickup_window_end: '',
    notes: '',
  });

  useEffect(() => {
    const loadInit = async () => {
      try {
        const [branchRes, distRes, boundaryRes, regionRes] = await Promise.all([
          branchApi.list(),
          locationApi.listDistricts().catch(() => ({ districts: [] })),
          geographyApi?.getRegionalBoundary
            ? geographyApi.getRegionalBoundary().catch(() => geographyApi?.getTamilNaduBoundary?.().catch(() => null))
            : geographyApi?.getTamilNaduBoundary?.().catch(() => null),
          regionsApi?.getActive ? regionsApi.getActive().catch(() => null) : Promise.resolve(null),
        ]);
        addressBookApi?.list?.().then((rows) => setSavedAddresses(rows || [])).catch(() => {});
        setBranches(branchRes);
        setDistricts(distRes.districts || []);
        setBoundaryGeoJson(boundaryRes);
        if (regionRes?.enforcement_enabled && Array.isArray(regionRes?.active_districts) && regionRes.active_districts.includes('VIRUDHUNAGAR')) {
          setPickupCoords({ lat: 9.45083, lng: 77.797669 });
          setDropCoords({ lat: 9.351634, lng: 77.921129 });
          setFormData((prev) => ({
            ...prev,
            sender_city: 'Sivakasi',
            sender_district: 'Virudhunagar',
            sender_pincode: '626123',
            receiver_city: 'Sattur',
            receiver_district: 'Virudhunagar',
            receiver_pincode: '626203',
          }));
        }
        if (branchRes.length >= 2) {
          setFormData((prev) => ({
            ...prev,
            origin_branch_id: branchRes[0].id.toString(),
            dest_branch_id: branchRes[1].id.toString(),
          }));
        }
      } catch (err) {
        console.error(err);
      }
    };
    loadInit();
  }, []);

  // Auto calculate quote on metric changes
  useEffect(() => {
    const fetchQuote = async () => {
      const w = parseFloat(formData.weight_kg);
      const l = parseFloat(formData.length_cm);
      const wi = parseFloat(formData.width_cm);
      const h = parseFloat(formData.height_cm);
      if (w > 0 && l > 0 && wi > 0 && h > 0) {
        try {
          const res = await parcelApi.quote({
            weight_kg: w,
            length_cm: l,
            width_cm: wi,
            height_cm: h,
            service_type: formData.service_type,
          });
          setQuote(res);
        } catch {
          // ignore
        }
      }
    };
    const timer = setTimeout(fetchQuote, 350);
    return () => clearTimeout(timer);
  }, [formData.weight_kg, formData.length_cm, formData.width_cm, formData.height_cm, formData.service_type]);

  // Nearest branch & preview route alternatives sync
  const refreshNearestAndRoutes = useCallback(async () => {
    if (!pickupCoords) return;
    try {
      const nearest = await serviceAreaApi.nearestBranch({
        sender_lat: pickupCoords.lat,
        sender_lng: pickupCoords.lng,
        pincode: formData.sender_pincode || undefined,
        district: formData.sender_district || undefined,
        weight_kg: parseFloat(formData.weight_kg) || 1.0,
      });
      setNearestBranchInfo(nearest);
      if (autoBranchSelect && nearest.selected_branch_id) {
        setFormData((prev) => ({ ...prev, origin_branch_id: String(nearest.selected_branch_id) }));
      }
    } catch (err: any) {
      setNearestBranchInfo({ error: err?.response?.data?.detail || 'No serviceable branch near selected pin.' });
    }

    if (pickupCoords && dropCoords) {
      try {
        const altsRes = await routeApi.getAlternatives({
          source_lat: pickupCoords.lat,
          source_lng: pickupCoords.lng,
          dest_lat: dropCoords.lat,
          dest_lng: dropCoords.lng,
          vehicle_type: 'VAN',
          max_alternatives: 3,
        });
        const mapped: AlternativeRouteResult[] = (altsRes.alternatives || []).map((a: any, i: number) => ({
          route_index: i,
          distance_m: Math.round((a.distance_km || 0) * 1000),
          duration_s: Math.round((a.duration_min || 0) * 60),
          geometry: a.geometry || [],
          road_names: a.road_names || [],
          steps: a.steps || [],
          label: a.label || `Option ${i + 1}`,
        }));
        setPreviewAlternatives(mapped);
        setSelectedAltIdx(0);
      } catch {
        setPreviewAlternatives([]);
      }
    }
  }, [pickupCoords, dropCoords, formData.sender_pincode, formData.sender_district, formData.weight_kg, autoBranchSelect]);

  useEffect(() => {
    const t = setTimeout(refreshNearestAndRoutes, 400);
    return () => clearTimeout(t);
  }, [refreshNearestAndRoutes]);

  const applyReverseGeocode = async (lat: number, lng: number, target: 'PICKUP' | 'DROP') => {
    try {
      const [res, ptChk] = await Promise.all([
        locationApi.reverseGeocode(lat, lng),
        geographyApi.validatePoint ? geographyApi.validatePoint(lat, lng).catch(() => null) : Promise.resolve(null),
      ]);
      if (!res.inside_tamil_nadu) {
        setPinWarning('Selected pin lies outside Tamil Nadu operational boundary.');
        setLocationConfirmed(false);
        return;
      }
      if (ptChk && ptChk.enforcement_enabled && ptChk.serviceable === false) {
        setPinWarning(
          ptChk.message_en ||
            'LogiFlows currently provides courier services within Virudhunagar district. Additional districts will be introduced in future releases.',
        );
        setLocationConfirmed(false);
        return;
      }
      if (res.requires_confirmation) {
        setPinWarning(`Low geocode confidence (${Math.round((res.confidence || 0) * 100)}%). Confirm exact street pin below.`);
        setLocationConfirmed(false);
      } else {
        setPinWarning(null);
        setLocationConfirmed(true);
      }

      if (target === 'PICKUP') {
        setPickupCoords({ lat, lng });
        setFormData((prev) => ({
          ...prev,
          sender_address: prev.sender_address || res.formatted_address || '',
          sender_city: res.city || prev.sender_city,
          sender_district: res.district || prev.sender_district,
          sender_pincode: res.pincode || prev.sender_pincode,
        }));
      } else {
        setDropCoords({ lat, lng });
        setFormData((prev) => ({
          ...prev,
          receiver_address: prev.receiver_address || res.formatted_address || '',
          receiver_city: res.city || prev.receiver_city,
          receiver_district: res.district || prev.receiver_district,
          receiver_pincode: res.pincode || prev.receiver_pincode,
        }));
      }
    } catch {
      // keep coords
    }
  };

  const handleGeocodeText = async (target: 'PICKUP' | 'DROP') => {
    setError('');
    try {
      const res =
        target === 'PICKUP'
          ? await locationApi.geocode({
              address: formData.sender_address || formData.sender_city,
              city: formData.sender_city,
              district: formData.sender_district,
              pincode: formData.sender_pincode,
            })
          : await locationApi.geocode({
              address: formData.receiver_address || formData.receiver_city,
              city: formData.receiver_city,
              district: formData.receiver_district,
              pincode: formData.receiver_pincode,
            });
      if (!res.inside_tamil_nadu || res.latitude == null) {
        setPinWarning(res.warnings?.[0] || 'Address falls outside Tamil Nadu service region.');
        setLocationConfirmed(false);
        return;
      }
      if (target === 'PICKUP') {
        setPickupCoords({ lat: res.latitude, lng: res.longitude });
        setFormData((prev) => ({
          ...prev,
          sender_district: res.district || prev.sender_district,
          sender_pincode: res.pincode || prev.sender_pincode,
        }));
      } else {
        setDropCoords({ lat: res.latitude, lng: res.longitude });
        setFormData((prev) => ({
          ...prev,
          receiver_district: res.district || prev.receiver_district,
          receiver_pincode: res.pincode || prev.receiver_pincode,
        }));
      }
      if (res.requires_confirmation) {
        setPinWarning(res.warnings?.[0] || 'Please confirm adjusted pin on the Tamil Nadu map.');
        setLocationConfirmed(false);
      } else {
        setPinWarning(null);
        setLocationConfirmed(true);
      }
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Geocoding failed');
    }
  };

  const handleUseCurrentLocation = () => {
    if (!('geolocation' in navigator)) {
      setError('Browser geolocation unavailable on this device.');
      return;
    }
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        applyReverseGeocode(pos.coords.latitude, pos.coords.longitude, pinMode);
      },
      () => setError('Location permission denied or unavailable.')
    );
  };

  const handleCompareCompanies = async (pref: 'FASTEST' | 'LOWEST_PRICE' = recPreference) => {
    setRecLoading(true);
    setRecError(null);
    setRecPreference(pref);
    try {
      const res = await ecosystemApi.getRecommendations({
        sender_city: formData.sender_city || formData.sender_district || 'Madurai',
        receiver_city: formData.receiver_city || formData.receiver_district || 'Chennai',
        weight_kg: parseFloat(formData.weight_kg) || 1.0,
        length_cm: parseFloat(formData.length_cm) || 20,
        width_cm: parseFloat(formData.width_cm) || 15,
        height_cm: parseFloat(formData.height_cm) || 10,
        service_type: formData.service_type,
        preference: pref,
        include_demo: true,
      });
      setRecommendations(res.recommendations || []);
      if (!res.recommendations?.length) {
        setRecError('No verified/eligible active companies match this direct or partner corridor yet.');
      }
    } catch (e: any) {
      setRecError(e?.response?.data?.detail || 'Could not load company comparison.');
    } finally {
      setRecLoading(false);
    }
  };

  const selectedOrigin = branches.find((item) => item.id.toString() === formData.origin_branch_id);
  const allowedDestBranches = selectedOrigin
    ? branches.filter(
        (item) => item.organization_id === selectedOrigin.organization_id && item.id.toString() !== formData.origin_branch_id
      )
    : branches;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');

    if (formData.sender_address.trim().length < 5 || formData.receiver_address.trim().length < 5) {
      setError('Sender and Receiver street addresses must each be at least 5 characters long.');
      return;
    }
    const w = parseFloat(formData.weight_kg);
    if (isNaN(w) || w < 0.01 || w > 1000) {
      setError('Weight must be between 0.01 kg and 1000 kg.');
      return;
    }

    setLoading(true);
    try {
      const res = await bookingApi.createDoorstepBooking({
        origin_branch_id: autoBranchSelect ? undefined : formData.origin_branch_id ? parseInt(formData.origin_branch_id) : undefined,
        dest_branch_id: autoBranchSelect ? undefined : formData.dest_branch_id ? parseInt(formData.dest_branch_id) : undefined,
        sender_name: formData.sender_name,
        sender_phone: formData.sender_phone,
        sender_email: formData.sender_email || undefined,
        sender_address: formData.sender_address,
        sender_city: formData.sender_city,
        sender_district: formData.sender_district || undefined,
        sender_state: formData.sender_state || 'Tamil Nadu',
        sender_pincode: formData.sender_pincode,
        origin_latitude: pickupCoords?.lat,
        origin_longitude: pickupCoords?.lng,
        receiver_name: formData.receiver_name,
        receiver_phone: formData.receiver_phone,
        receiver_email: formData.receiver_email || undefined,
        receiver_address: formData.receiver_address,
        receiver_city: formData.receiver_city,
        receiver_district: formData.receiver_district || undefined,
        receiver_state: formData.receiver_state || 'Tamil Nadu',
        receiver_pincode: formData.receiver_pincode,
        dest_latitude: dropCoords?.lat,
        dest_longitude: dropCoords?.lng,
        weight_kg: parseFloat(formData.weight_kg),
        length_cm: parseFloat(formData.length_cm),
        width_cm: parseFloat(formData.width_cm),
        height_cm: parseFloat(formData.height_cm),
        service_type: formData.service_type,
        quotation_id: persistentQuotation?.id,
        payment_method_preference: formData.payment_method_preference,
        is_cod: formData.is_cod || ['COD', 'CASH_ON_DELIVERY'].includes(formData.payment_method_preference),
        cod_amount: formData.is_cod || ['COD', 'CASH_ON_DELIVERY'].includes(formData.payment_method_preference) ? parseFloat(formData.cod_amount || '0') : 0,
        pickup_window_start: formData.pickup_window_start ? new Date(formData.pickup_window_start).toISOString() : undefined,
        pickup_window_end: formData.pickup_window_end ? new Date(formData.pickup_window_end).toISOString() : undefined,
        special_instructions: formData.notes || undefined,
        location_confirmed: locationConfirmed,
        auto_dispatch_pickup: true,
      });
      navigate(`/parcels/${res.tracking_number}`);
    } catch (err: any) {
      setError(err.response?.data?.detail || 'Failed to book parcel. Verify Tamil Nadu address & PIN.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="max-w-6xl mx-auto space-y-6 animate-in fade-in duration-300">
      <PageHeader
        title="Create Consignment Booking — Doorstep & Map Pin"
        badge="VIRUDHUNAGAR PROTOTYPE • DOORSTEP PARCEL BOOKING"
        subtitle="Pin your pickup and drop locations, auto-select the nearest serviceable origin branch, and preview verified multi-alternative routes."
      />

      {/* 6-Step Guided Customer Booking Progress (§24) */}
      <nav aria-label="Booking Steps" className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2">
        {[
          { num: 1, label: 'Service Area', active: Boolean(pickupCoords && dropCoords) },
          { num: 2, label: 'Sender Details', active: formData.sender_address.trim().length >= 5 },
          { num: 3, label: 'Receiver Details', active: formData.receiver_address.trim().length >= 5 },
          { num: 4, label: 'Parcel Specs', active: parseFloat(formData.weight_kg) > 0 },
          { num: 5, label: 'Courier & Quote', active: Boolean(quote || persistentQuotation) },
          { num: 6, label: 'Payment & Confirm', active: Boolean(formData.payment_method_preference) },
        ].map((step) => (
          <div
            key={step.num}
            className={`px-3 py-2 rounded-xl border text-xs flex items-center gap-2 ${
              step.active
                ? 'bg-[#1558C9]/8 border-[#1558C9]/30 text-[#030407]'
                : 'bg-[var(--surface)] border-[var(--border)] text-[var(--ink-muted)]'
            }`}
          >
            <span
              className={`w-5 h-5 rounded-full flex items-center justify-center text-[10px] font-mono font-bold shrink-0 ${
                step.active ? 'bg-[#1558C9] text-white' : 'bg-[var(--surface-2)] text-[var(--ink-muted)]'
              }`}
            >
              {step.num}
            </span>
            <span className="font-medium truncate">{step.label}</span>
          </div>
        ))}
      </nav>

      {error && (
        <div className="p-3.5 rounded-xl bg-rose-50/80 border border-rose-300 flex items-center gap-3 text-xs text-rose-800">
          <AlertCircle className="w-5 h-5 shrink-0 text-rose-600" />
          <span>{error}</span>
        </div>
      )}

      {pinWarning && (
        <div className="p-3.5 rounded-xl bg-amber-50 border border-amber-300 flex flex-wrap items-center justify-between gap-3 text-xs text-amber-900">
          <div className="flex items-center gap-2">
            <MapPin className="w-4 h-4 text-amber-700 shrink-0" />
            <span>{pinWarning}</span>
          </div>
          {!locationConfirmed && (
            <button
              type="button"
              onClick={() => {
                setLocationConfirmed(true);
                setPinWarning(null);
              }}
              className="px-3 py-1 rounded-full bg-amber-700 text-white font-semibold text-[11px] cursor-pointer"
            >
              Confirm Pin on Map
            </button>
          )}
        </div>
      )}

      <form onSubmit={handleSubmit} className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        <div className="lg:col-span-8 space-y-6">
          {/* Interactive Map Pin Picker & Multi-Alternative Route Preview */}
          <div className="bg-[var(--surface)] p-5 rounded-2xl border border-[var(--border)] shadow-[1.5px_2px_0_var(--border-strong,#DDD3C5)] space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-xs font-mono font-bold text-[var(--ink)] uppercase tracking-wider flex items-center gap-2">
                <MapPin className="w-4 h-4 text-emerald-600" />
                01. Interactive Virudhunagar Pickup &amp; Drop Map Pin
              </h3>
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={() => setPinMode('PICKUP')}
                  className={`px-3 py-1 rounded-full text-[11px] font-mono font-bold border cursor-pointer ${
                    pinMode === 'PICKUP' ? 'bg-emerald-600 text-white border-emerald-700' : 'bg-white text-stone-700'
                  }`}
                >
                  Set Pickup Pin (P)
                </button>
                <button
                  type="button"
                  onClick={() => setPinMode('DROP')}
                  className={`px-3 py-1 rounded-full text-[11px] font-mono font-bold border cursor-pointer ${
                    pinMode === 'DROP' ? 'bg-blue-600 text-white border-blue-700' : 'bg-white text-stone-700'
                  }`}
                >
                  Set Drop Pin (D)
                </button>
                <button
                  type="button"
                  onClick={handleUseCurrentLocation}
                  className="px-3 py-1 rounded-full text-[11px] font-mono font-semibold border border-stone-300 bg-stone-50 text-stone-800 flex items-center gap-1 cursor-pointer"
                >
                  <LocateFixed className="w-3.5 h-3.5 text-blue-600" />
                  Use My Location
                </button>
              </div>
            </div>

            <TamilNaduMap
              boundaryGeoJson={boundaryGeoJson}
              pinPickingMode={true}
              onMapClickCoords={(lat, lng) => applyReverseGeocode(lat, lng, pinMode)}
              pickupPin={pickupCoords ? { latitude: pickupCoords.lat, longitude: pickupCoords.lng, label: `Pickup: ${formData.sender_city}` } : null}
              dropPin={dropCoords ? { latitude: dropCoords.lat, longitude: dropCoords.lng, label: `Drop: ${formData.receiver_city}` } : null}
              onDragPickupPin={(lat, lng) => applyReverseGeocode(lat, lng, 'PICKUP')}
              onDragDropPin={(lat, lng) => applyReverseGeocode(lat, lng, 'DROP')}
              alternatives={previewAlternatives}
              selectedAlternativeIdx={selectedAltIdx}
              onSelectAlternative={setSelectedAltIdx}
              primaryGeometry={previewAlternatives[selectedAltIdx]?.geometry}
              heightClassName="h-[310px]"
            />

            {previewAlternatives.length > 0 && (
              <div className="flex flex-wrap gap-2 pt-1">
                {previewAlternatives.map((alt, i) => (
                  <button
                    key={i}
                    type="button"
                    onClick={() => setSelectedAltIdx(i)}
                    className={`px-3 py-1 rounded-full text-[11px] font-mono font-semibold border cursor-pointer ${
                      selectedAltIdx === i
                        ? 'bg-blue-600 text-white border-blue-700'
                        : 'bg-white text-stone-700 border-stone-300'
                    }`}
                  >
                    {alt.label || `Corridor ${i + 1}`}: {Math.round(alt.duration_s / 60)} min · {(alt.distance_m / 1000).toFixed(1)} km
                  </button>
                ))}
              </div>
            )}
          </div>

          {/* Multi-Company Recommendation & Nearest Branch Selection */}
          <div className="bg-[var(--surface)] p-5 rounded-2xl border border-[var(--border)] shadow-[1.5px_2px_0_var(--border-strong,#DDD3C5)] space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-xs font-mono font-bold text-[var(--ink)] uppercase tracking-wider flex items-center gap-2">
                <Truck className="w-4 h-4 text-[var(--accent)]" />
                02. Courier Company Comparison & Branch Selection
              </h3>
              <label className="flex items-center gap-2 text-xs font-mono cursor-pointer">
                <input
                  type="checkbox"
                  checked={autoBranchSelect}
                  onChange={(e) => {
                    setAutoBranchSelect(e.target.checked);
                    if (e.target.checked) setSelectedRecOrgId(null);
                  }}
                />
                Auto-Select Nearest Serviceable Branch
              </label>
            </div>

            <div className="p-3.5 rounded-xl bg-slate-50 border border-slate-200 space-y-2.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2 text-xs font-semibold text-slate-900">
                  <Building2 className="w-4 h-4 text-blue-600" />
                  <span>Compare Eligible Tamil Nadu Courier Companies</span>
                </div>
                <div className="flex flex-wrap items-center gap-1.5">
                  <button
                    type="button"
                    onClick={() => handleCompareCompanies('FASTEST')}
                    disabled={recLoading}
                    className={`px-2.5 py-1 rounded-full text-[11px] font-mono font-bold border cursor-pointer ${
                      recPreference === 'FASTEST'
                        ? 'bg-[#030407] text-[#D4FF24] border-slate-900'
                        : 'bg-white text-slate-700 border-slate-300'
                    }`}
                  >
                    <Sparkles className="w-3 h-3 inline mr-1" />
                    Fastest SLA
                  </button>
                  <button
                    type="button"
                    onClick={() => handleCompareCompanies('LOWEST_PRICE')}
                    disabled={recLoading}
                    className={`px-2.5 py-1 rounded-full text-[11px] font-mono font-bold border cursor-pointer ${
                      recPreference === 'LOWEST_PRICE'
                        ? 'bg-blue-600 text-white border-blue-700'
                        : 'bg-white text-slate-700 border-slate-300'
                    }`}
                  >
                    Lowest Price
                  </button>
                  <button
                    type="button"
                    onClick={() => handleCompareCompanies(recPreference)}
                    disabled={recLoading}
                    className="px-3 py-1 rounded-full text-[11px] font-mono font-bold bg-blue-600 hover:bg-blue-700 text-white cursor-pointer"
                  >
                    {recLoading ? 'Comparing...' : 'Compare Partners'}
                  </button>
                </div>
              </div>
              {recError && <p className="text-[11px] font-mono text-amber-800">{recError}</p>}
              {recommendations.length > 0 && (
                <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5 pt-1">
                  {recommendations.slice(0, 6).map((opt: any) => {
                    const isPicked = selectedRecOrgId === opt.organization_id;
                    return (
                      <div
                        key={`${opt.organization_id}-${opt.origin_branch_id}`}
                        className={`p-3 rounded-xl border text-xs space-y-1.5 transition-colors ${
                          isPicked ? 'bg-blue-50 border-blue-500' : 'bg-white border-slate-200'
                        }`}
                      >
                        <div className="flex items-start justify-between gap-2">
                          <div>
                            <div className="font-bold text-slate-900">{opt.company_name}</div>
                            <div className="text-[10px] font-mono text-slate-500">
                              {opt.onboarding_status} • {opt.pricing_source}
                            </div>
                          </div>
                          <div className="text-right font-mono">
                            <div className="font-bold text-blue-700">₹{opt.quoted_price_inr}</div>
                            <div className="text-[10px] text-slate-500">~{opt.estimated_transit_hours} hrs</div>
                          </div>
                        </div>
                        <p className="text-[11px] text-slate-600">{opt.explanation}</p>
                        <div className="flex items-center justify-between pt-1">
                          <span className="text-[10px] font-mono text-slate-500">
                            {opt.uses_partner_network ? `Partner: ${opt.partner_org_name}` : 'Direct Branch Corridor'}
                          </span>
                          <button
                            type="button"
                            onClick={() => {
                              setAutoBranchSelect(false);
                              setSelectedRecOrgId(opt.organization_id);
                              setFormData((prev) => ({
                                ...prev,
                                origin_branch_id: String(opt.origin_branch_id),
                                dest_branch_id: String(opt.dest_branch_id),
                              }));
                            }}
                            className={`px-2.5 py-1 rounded-lg text-[11px] font-mono font-bold cursor-pointer ${
                              isPicked
                                ? 'bg-blue-600 text-white'
                                : 'bg-slate-900 text-[#D4FF24] hover:bg-slate-800'
                            }`}
                          >
                            {isPicked ? 'Selected' : 'Select Carrier'}
                          </button>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>

            {nearestBranchInfo && !nearestBranchInfo.error && (
              <div className="p-3 rounded-xl bg-emerald-50/70 border border-emerald-200 text-xs text-emerald-950 flex items-start gap-2">
                <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0 mt-0.5" />
                <div>
                  <strong>{nearestBranchInfo.selected_branch_name}</strong> ({nearestBranchInfo.resolved_district} District) —{' '}
                  {nearestBranchInfo.selection_reason}
                </div>
              </div>
            )}
            {nearestBranchInfo?.error && (
              <div className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-xs text-rose-800">
                {nearestBranchInfo.error}
              </div>
            )}

            {!autoBranchSelect && (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div>
                  <label className="block text-[11px] font-mono font-bold uppercase text-[var(--ink-muted)] mb-1">
                    Origin Branch *
                  </label>
                  <select
                    value={formData.origin_branch_id}
                    onChange={(e) => setFormData({ ...formData, origin_branch_id: e.target.value })}
                    className="w-full px-3 py-2 border rounded-xl text-xs font-mono"
                  >
                    {branches.map((b) => (
                      <option key={b.id} value={b.id}>
                        {b.branch_name} ({b.city})
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-[11px] font-mono font-bold uppercase text-[var(--ink-muted)] mb-1">
                    Destination Branch *
                  </label>
                  <select
                    value={formData.dest_branch_id}
                    onChange={(e) => setFormData({ ...formData, dest_branch_id: e.target.value })}
                    className="w-full px-3 py-2 border rounded-xl text-xs font-mono"
                  >
                    {allowedDestBranches.map((b) => (
                      <option key={b.id} value={b.id}>
                        {b.branch_name} ({b.city})
                      </option>
                    ))}
                  </select>
                </div>
              </div>
            )}
          </div>

          {/* Sender & Receiver Address Details */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-6">
            <div className="bg-[var(--surface)] p-5 rounded-2xl border border-[var(--border)] space-y-3">
              <div className="flex items-center justify-between">
                <h3 className="text-xs font-mono font-bold text-[var(--accent)] uppercase tracking-wider">
                  03. Sender (Doorstep Pickup)
                </h3>
                <button
                  type="button"
                  onClick={() => handleGeocodeText('PICKUP')}
                  className="text-[11px] font-mono text-blue-700 hover:underline flex items-center gap-1 cursor-pointer"
                >
                  <Search className="w-3 h-3" /> Locate Address
                </button>
              </div>
              {savedAddresses.length > 0 && (
                <div className="flex items-center justify-between gap-2">
                  <select
                    aria-label="Fill sender from address book"
                    defaultValue=""
                    onChange={(e) => {
                      const picked = savedAddresses.find((a) => String(a.id) === e.target.value);
                      if (!picked) return;
                      setFormData((prev) => ({
                        ...prev,
                        sender_name: picked.contact_name || prev.sender_name,
                        sender_phone: picked.contact_phone || prev.sender_phone,
                        sender_address: picked.address_line || prev.sender_address,
                        sender_city: picked.city || prev.sender_city,
                        sender_district: picked.district || prev.sender_district,
                        sender_state: picked.state || prev.sender_state,
                        sender_pincode: picked.pincode || prev.sender_pincode,
                      }));
                    }}
                    className="w-full px-2.5 py-1.5 rounded-lg border border-slate-200 bg-slate-50 text-[11px] font-mono"
                  >
                    <option value="">Fill from Address Book...</option>
                    {savedAddresses.map((a) => (
                      <option key={a.id} value={a.id}>
                        {a.label} — {a.contact_name} ({a.city})
                      </option>
                    ))}
                  </select>
                  <Link to="/bulk-booking" className="text-[11px] font-mono text-[#1558C9] hover:underline whitespace-nowrap">
                    Bulk CSV
                  </Link>
                </div>
              )}
              <input
                type="text"
                name="sender_name"
                required
                value={formData.sender_name}
                onChange={(e) => setFormData({ ...formData, sender_name: e.target.value })}
                placeholder="Sender Name *"
                className="w-full px-3 py-2 border rounded-xl text-xs"
              />
              <input
                type="text"
                required
                value={formData.sender_phone}
                onChange={(e) => setFormData({ ...formData, sender_phone: e.target.value })}
                placeholder="Sender Phone *"
                className="w-full px-3 py-2 border rounded-xl text-xs"
              />
              <textarea
                rows={2}
                required
                value={formData.sender_address}
                onChange={(e) => setFormData({ ...formData, sender_address: e.target.value })}
                placeholder="Door No, Street, Locality (e.g. 24 80 Feet Road, Anna Nagar, Madurai) *"
                className="w-full px-3 py-2 border rounded-xl text-xs"
              />
              <div className="grid grid-cols-3 gap-2">
                <input
                  type="text"
                  required
                  value={formData.sender_pincode}
                  onChange={(e) => setFormData({ ...formData, sender_pincode: e.target.value })}
                  placeholder="PIN"
                  className="px-2 py-1.5 border rounded-lg text-xs"
                />
                <input
                  type="text"
                  required
                  value={formData.sender_city}
                  onChange={(e) => setFormData({ ...formData, sender_city: e.target.value })}
                  placeholder="City"
                  className="px-2 py-1.5 border rounded-lg text-xs"
                />
                <select
                  value={formData.sender_district}
                  onChange={(e) => setFormData({ ...formData, sender_district: e.target.value })}
                  className="px-2 py-1.5 border rounded-lg text-xs"
                >
                  <option value="">District</option>
                  {districts.map((d) => (
                    <option key={d.district} value={d.district}>
                      {d.district}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div className="bg-[var(--surface)] p-5 rounded-2xl border border-[var(--border)] space-y-3">
              <div className="flex items-center justify-between">
                <h3 className="text-xs font-mono font-bold text-emerald-700 uppercase tracking-wider">
                  04. Receiver (Destination)
                </h3>
                <button
                  type="button"
                  onClick={() => handleGeocodeText('DROP')}
                  className="text-[11px] font-mono text-blue-700 hover:underline flex items-center gap-1 cursor-pointer"
                >
                  <Search className="w-3 h-3" /> Locate Address
                </button>
              </div>
              <input
                type="text"
                required
                value={formData.receiver_name}
                onChange={(e) => setFormData({ ...formData, receiver_name: e.target.value })}
                placeholder="Receiver Name *"
                className="w-full px-3 py-2 border rounded-xl text-xs"
              />
              <input
                type="text"
                required
                value={formData.receiver_phone}
                onChange={(e) => setFormData({ ...formData, receiver_phone: e.target.value })}
                placeholder="Receiver Phone *"
                className="w-full px-3 py-2 border rounded-xl text-xs"
              />
              <textarea
                rows={2}
                required
                value={formData.receiver_address}
                onChange={(e) => setFormData({ ...formData, receiver_address: e.target.value })}
                placeholder="Door No, Street, Locality (e.g. 114 Velachery Main Road, Chennai) *"
                className="w-full px-3 py-2 border rounded-xl text-xs"
              />
              <div className="grid grid-cols-3 gap-2">
                <input
                  type="text"
                  required
                  value={formData.receiver_pincode}
                  onChange={(e) => setFormData({ ...formData, receiver_pincode: e.target.value })}
                  placeholder="PIN"
                  className="px-2 py-1.5 border rounded-lg text-xs"
                />
                <input
                  type="text"
                  required
                  value={formData.receiver_city}
                  onChange={(e) => setFormData({ ...formData, receiver_city: e.target.value })}
                  placeholder="City"
                  className="px-2 py-1.5 border rounded-lg text-xs"
                />
                <select
                  value={formData.receiver_district}
                  onChange={(e) => setFormData({ ...formData, receiver_district: e.target.value })}
                  className="px-2 py-1.5 border rounded-lg text-xs"
                >
                  <option value="">District</option>
                  {districts.map((d) => (
                    <option key={d.district} value={d.district}>
                      {d.district}
                    </option>
                  ))}
                </select>
              </div>
            </div>
          </div>

          {/* Parcel Specs & Pickup Time Window */}
          <div className="bg-[var(--surface)] p-5 rounded-2xl border border-[var(--border)] space-y-4">
            <h3 className="text-xs font-mono font-bold text-[var(--ink)] uppercase tracking-wider">
              05. Parcel Metrics, Windows & Special Instructions
            </h3>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
              <div>
                <label className="block text-[10px] font-bold uppercase mb-1">Weight (kg) *</label>
                <input
                  type="number"
                  step="0.1"
                  min="0.1"
                  required
                  value={formData.weight_kg}
                  onChange={(e) => setFormData({ ...formData, weight_kg: e.target.value })}
                  className="w-full px-3 py-2 border rounded-xl text-xs"
                />
              </div>
              <div>
                <label className="block text-[10px] font-bold uppercase mb-1">Length (cm) *</label>
                <input
                  type="number"
                  min="1"
                  required
                  value={formData.length_cm}
                  onChange={(e) => setFormData({ ...formData, length_cm: e.target.value })}
                  className="w-full px-3 py-2 border rounded-xl text-xs"
                />
              </div>
              <div>
                <label className="block text-[10px] font-bold uppercase mb-1">Width (cm) *</label>
                <input
                  type="number"
                  min="1"
                  required
                  value={formData.width_cm}
                  onChange={(e) => setFormData({ ...formData, width_cm: e.target.value })}
                  className="w-full px-3 py-2 border rounded-xl text-xs"
                />
              </div>
              <div>
                <label className="block text-[10px] font-bold uppercase mb-1">Height (cm) *</label>
                <input
                  type="number"
                  min="1"
                  required
                  value={formData.height_cm}
                  onChange={(e) => setFormData({ ...formData, height_cm: e.target.value })}
                  className="w-full px-3 py-2 border rounded-xl text-xs"
                />
              </div>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label className="block text-[10px] font-bold uppercase mb-1">Service Tier *</label>
                <select
                  value={formData.service_type}
                  onChange={(e) => setFormData({ ...formData, service_type: e.target.value })}
                  className="w-full px-3 py-2 border rounded-xl text-xs"
                >
                  <option value="EXPRESS">Express Priority (Inter-Hub)</option>
                  <option value="STANDARD">Standard Ground (3-5 Days)</option>
                  <option value="OVERNIGHT">Overnight Priority</option>
                  <option value="SAME_DAY">Same Day Direct Courier</option>
                </select>
              </div>
              <div>
                <label className="block text-[10px] font-bold uppercase mb-1">Special Pickup Notes</label>
                <input
                  type="text"
                  value={formData.notes}
                  onChange={(e) => setFormData({ ...formData, notes: e.target.value })}
                  placeholder="Fragile / Gate code / Call on arrival"
                  className="w-full px-3 py-2 border rounded-xl text-xs"
                />
              </div>
            </div>
          </div>
        </div>

        {/* Right Sticky Pricing & Confirm Panel */}
        <div className="lg:col-span-4 bg-[var(--surface)] p-6 rounded-2xl border border-[var(--border)] shadow-[1.5px_2px_0_var(--border-strong,#DDD3C5)] space-y-5 sticky top-24">
          <div className="flex items-center gap-2 pb-3 border-b border-[var(--border)]/60">
            <Calculator className="w-5 h-5 text-[var(--accent)]" />
            <h3 className="font-mono font-bold text-[var(--ink)] text-xs uppercase tracking-wider">
              Doorstep Quote & Auto-Dispatch
            </h3>
          </div>

          {persistentQuotation ? (
            <div className="space-y-2 text-xs font-mono">
              <div className="p-2.5 rounded-xl bg-[#030407] text-white flex justify-between items-center">
                <span>Quote #{persistentQuotation.quotation_number}</span>
                <span className="text-[#D4FF24]">{persistentQuotation.distance_km} km ({persistentQuotation.distance_provider})</span>
              </div>
              <div className="flex justify-between text-[var(--ink-muted)]">
                <span>Chargeable Weight:</span>
                <span className="font-bold text-[var(--accent)]">{persistentQuotation.chargeable_weight_kg} kg</span>
              </div>
              <div className="flex justify-between text-[var(--ink-muted)]">
                <span>Base + Distance + Weight:</span>
                <span className="text-[var(--ink)]">
                  ₹{(Number(persistentQuotation.base_charge) + Number(persistentQuotation.distance_charge) + Number(persistentQuotation.weight_charge)).toFixed(2)}
                </span>
              </div>
              <div className="flex justify-between text-[var(--ink-muted)]">
                <span>CGST + SGST / IGST:</span>
                <span className="text-[var(--ink)]">₹{persistentQuotation.tax_amount}</span>
              </div>
              {Number(persistentQuotation.cod_fee) > 0 && (
                <div className="flex justify-between text-[var(--ink-muted)]">
                  <span>COD Service Fee:</span>
                  <span className="text-[var(--ink)]">₹{persistentQuotation.cod_fee}</span>
                </div>
              )}
              <div className="pt-2 border-t border-[var(--border)] flex justify-between items-center text-sm">
                <span className="font-bold text-[var(--ink)]">Shipping Total:</span>
                <span className="text-2xl font-mono font-black text-[var(--accent)]">₹{persistentQuotation.total_amount}</span>
              </div>
            </div>
          ) : quote ? (
            <div className="space-y-2.5 text-xs font-mono">
              <div className="flex justify-between text-[var(--ink-muted)]">
                <span>Chargeable Weight:</span>
                <span className="font-bold text-[var(--accent)]">{quote.chargeable_weight_kg} kg</span>
              </div>
              <div className="flex justify-between text-[var(--ink-muted)]">
                <span>Base + Weight + Service:</span>
                <span className="text-[var(--ink)]">₹{(quote.base_charge + quote.weight_charge + quote.service_charge).toFixed(2)}</span>
              </div>
              <div className="flex justify-between text-[var(--ink-muted)]">
                <span>GST (18%):</span>
                <span className="text-[var(--ink)]">₹{quote.tax_amount}</span>
              </div>
              <div className="pt-3 border-t border-[var(--border)] flex justify-between items-center text-sm">
                <span className="font-bold text-[var(--ink)]">Total Payable:</span>
                <span className="text-2xl font-mono font-black text-[var(--accent)]">₹{quote.total_charge}</span>
              </div>
            </div>
          ) : (
            <p className="text-xs text-stone-400 py-4 text-center font-mono">Enter parcel metrics to calculate quote.</p>
          )}

          <div className="space-y-2 pt-2 border-t border-[var(--border)] text-xs">
            <label className="block font-bold uppercase text-[10px]">Payment Method</label>
            <select
              aria-label="Payment Method"
              value={formData.payment_method_preference}
              onChange={(e) => {
                const val = e.target.value;
                setFormData({
                  ...formData,
                  payment_method_preference: val,
                  is_cod: ['COD', 'CASH_ON_DELIVERY'].includes(val),
                });
              }}
              className="w-full px-3 py-2 border rounded-xl text-xs"
            >
              <option value="UPI">UPI (Online Prepaid)</option>
              <option value="CARD">Debit / Credit Card</option>
              <option value="ONLINE">Net Banking / Online</option>
              <option value="CASH_ON_PICKUP">Cash at Pickup</option>
              <option value="COD">Cash on Delivery (Merchant COD)</option>
              <option value="CORPORATE_CREDIT">Corporate Credit Account</option>
            </select>
            {(['COD', 'CASH_ON_DELIVERY'].includes(formData.payment_method_preference) || formData.is_cod) && (
              <div>
                <label className="block font-bold uppercase text-[10px] mb-1">Merchant COD Amount (INR)</label>
                <input
                  type="number"
                  min="0"
                  step="0.01"
                  value={formData.cod_amount}
                  onChange={(e) => setFormData({ ...formData, cod_amount: e.target.value })}
                  className="w-full px-3 py-2 border rounded-xl text-xs"
                />
              </div>
            )}
            <button
              type="button"
              onClick={async () => {
                try {
                  const qt = await financeApi.calculateQuotation({
                    organization_id: selectedRecOrgId || selectedOrigin?.organization_id,
                    origin_branch_id: formData.origin_branch_id ? parseInt(formData.origin_branch_id) : undefined,
                    dest_branch_id: formData.dest_branch_id ? parseInt(formData.dest_branch_id) : undefined,
                    service_type: formData.service_type,
                    sender_city: formData.sender_city,
                    sender_district: formData.sender_district,
                    sender_state: formData.sender_state,
                    receiver_city: formData.receiver_city,
                    receiver_district: formData.receiver_district,
                    receiver_state: formData.receiver_state,
                    origin_latitude: pickupCoords?.lat,
                    origin_longitude: pickupCoords?.lng,
                    dest_latitude: dropCoords?.lat,
                    dest_longitude: dropCoords?.lng,
                    weight_kg: Number(formData.weight_kg || 1),
                    length_cm: Number(formData.length_cm || 20),
                    width_cm: Number(formData.width_cm || 15),
                    height_cm: Number(formData.height_cm || 10),
                    is_cod: formData.is_cod || ['COD', 'CASH_ON_DELIVERY'].includes(formData.payment_method_preference),
                    cod_amount: Number(formData.cod_amount || 0),
                    payment_method_preference: formData.payment_method_preference,
                  });
                  setPersistentQuotation(qt);
                } catch (err: any) {
                  setError(err?.response?.data?.detail || 'Failed to generate verified quotation.');
                }
              }}
              className="w-full py-2 px-3 rounded-xl border border-[#1558C9] text-[#1558C9] font-semibold hover:bg-blue-50 cursor-pointer"
            >
              Lock Official Tax Quotation
            </button>
          </div>

          <button
            type="submit"
            disabled={loading}
            className="w-full py-3.5 px-4 rounded-xl bg-blue-600 hover:bg-blue-700 text-white font-bold text-xs shadow-xs flex items-center justify-center gap-2 cursor-pointer"
          >
            {loading ? 'Dispatching Pickup Agent...' : 'Book & Dispatch Nearby Agent'}
            <ArrowRight className="w-4 h-4" />
          </button>
        </div>
      </form>
    </div>
  );
};
