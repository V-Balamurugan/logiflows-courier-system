import React, { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  Search,
  Calculator,
  ArrowRight,
  CheckCircle2,
  Package,
  MapPin,
  Truck,
  ShieldCheck,
  UserCheck,
  Languages,
  Building2,
  ChevronDown,
} from 'lucide-react';
import { parcelApi } from '../api';
import { regionsApi } from '../api/regions';
import { IsometricHeroScene, IsometricNodeIcon } from '../design-system/components/IsometricIllustrations';

export const LandingPage: React.FC = () => {
  const [trackingNumber, setTrackingNumber] = useState('');
  const [quoteWeight, setQuoteWeight] = useState('2.0');
  const [quoteLength, setQuoteLength] = useState('20');
  const [quoteWidth, setQuoteWidth] = useState('15');
  const [quoteHeight, setQuoteHeight] = useState('10');
  const [quoteService, setQuoteService] = useState('STANDARD');
  const [quoteResult, setQuoteResult] = useState<any>(null);
  const [quoteLoading, setQuoteLoading] = useState(false);
  const [lang, setLang] = useState<'en' | 'ta'>('en');
  const [regionSummary, setRegionSummary] = useState<any | null>(null);
  const [serviceQuery, setServiceQuery] = useState('');
  const [serviceCheckResult, setServiceCheckResult] = useState<any | null>(null);
  const [serviceChecking, setServiceChecking] = useState(false);
  const [openFaqIdx, setOpenFaqIdx] = useState<number | null>(null);

  useEffect(() => {
    regionsApi?.getActive?.().then(setRegionSummary).catch(() => {});
  }, []);

  const handleCheckServiceability = async (e: React.FormEvent) => {
    e.preventDefault();
    const q = serviceQuery.trim();
    if (!q) return;
    setServiceChecking(true);
    try {
      const isPin = /^\d{6}$/.test(q);
      const res = await regionsApi.checkServiceability(isPin ? { pincode: q } : { city: q });
      setServiceCheckResult(res);
    } catch {
      setServiceCheckResult({
        serviceable: false,
        message_en: 'Unable to check service availability right now. Please try again.',
      });
    } finally {
      setServiceChecking(false);
    }
  };

  const navigate = useNavigate();

  const copy = {
    en: {
      badge: 'CURRENTLY SERVING VIRUDHUNAGAR DISTRICT, TAMIL NADU',
      heroTitle1: 'Reliable courier delivery',
      heroTitle2: 'across Virudhunagar.',
      heroDesc:
        'Book your parcel from home in minutes, follow every pickup and branch update live, and confirm delivery safely with a private one-time code.',
      bookParcel: 'Book a Parcel',
      trackParcel: 'Track Your Parcel',
      viewShipments: 'View My Shipments',
      checkAvailability: 'Check Service & Rates',
      stepsEyebrow: 'HOW OUR SERVICE WORKS',
      stepsTitle: '6 Simple Steps From Your Door to Theirs',
      stepsDesc:
        'You do not need any logistics experience. Follow these straightforward steps for every parcel.',
      steps: [
        { num: '1', title: 'Book your parcel online', desc: 'Enter pickup and delivery addresses, select parcel weight, and confirm your booking.' },
        { num: '2', title: 'Our courier team assigns a pickup agent', desc: 'Our local branch team reviews your booking and assigns a pickup partner.' },
        { num: '3', title: 'Parcel collected from your location', desc: 'Your pickup partner arrives at your doorstep and scans the parcel QR code.' },
        { num: '4', title: 'Travels through our district network', desc: 'Your parcel moves safely between verified local branches inside Virudhunagar district.' },
        { num: '5', title: 'Delivery agent brings it to the receiver', desc: 'A local delivery partner collects your parcel for doorstep delivery.' },
        { num: '6', title: 'Receiver securely confirms delivery', desc: 'The receiver verifies delivery with a private 6-digit OTP and digital signature.' },
      ],
    },
    ta: {
      badge: 'தற்போது விருதுநகர் மாவட்டம், தமிழ்நாட்டில் சேவை வழங்குகிறது',
      heroTitle1: 'விருதுநகர் முழுவதும்',
      heroTitle2: 'நம்பகமான கூரியர் சேவை.',
      heroDesc:
        'வீட்டிலிருந்தே நிமிடங்களில் பார்சல் பதிவு செய்யுங்கள், நேரடி நிலை அறியுங்கள், மற்றும் OTP மூலம் பாதுகாப்பாக பெறுங்கள்.',
      bookParcel: 'பார்சல் பதிவு செய்',
      trackParcel: 'பார்சல் நிலை அறி',
      viewShipments: 'என் பார்சல்கள்',
      checkAvailability: 'சேவை & கட்டணம் பார்',
      stepsEyebrow: 'சேவை செயல்படும் விதம்',
      stepsTitle: 'உங்கள் வீட்டிலிருந்து பெறுநர் வரை 6 எளிய படிகள்',
      stepsDesc: 'எந்த தொழில்நுட்ப அறிவும் தேவையில்லை. ஒவ்வொரு பார்சலும் பாதுகாப்பாக செல்லும்.',
      steps: [
        { num: '1', title: 'ஆன்லைனில் பார்சல் பதிவு செய்யுங்கள்', desc: 'அனுப்புநர் மற்றும் பெறுநர் முகவரியை உள்ளிட்டு முன்பதிவு செய்யுங்கள்.' },
        { num: '2', title: 'எங்கள் குழு பிக்அப் முகவரை நியமிக்கும்', desc: 'உங்கள் முன்பதிவு சரிபார்க்கப்பட்டு பிக்அப் முகவர் நியமிக்கப்படுவார்.' },
        { num: '3', title: 'உங்கள் முகவரியில் பார்சல் பெறப்படும்', desc: 'முகவர் உங்கள் வீட்டிற்கு வந்து QR குறியீடு மூலம் பார்சலைப் பெறுவார்.' },
        { num: '4', title: 'கிளைகள் வழியாக பாதுகாப்பாக பயணிக்கும்', desc: 'விருதுநகர் மாவட்டத்தில் உள்ள அங்கீகரிக்கப்பட்ட கிளைகள் வழியாக அனுப்பப்படும்.' },
        { num: '5', title: 'டெலிவரி முகவர் பெறுநரிடம் கொண்டு வருவார்', desc: 'பெறுநர் பகுதி கிளையிலிருந்து முகவர் பார்சலை எடுத்து வருவார்.' },
        { num: '6', title: 'பெறுநர் OTP மற்றும் கையொப்பத்துடன் உறுதி செய்வார்', desc: 'தனிப்பட்ட 6-இலக்க OTP மற்றும் கையொப்பம் மூலம் டெலிவரி நிறைவடையும்.' },
      ],
    },
  }[lang];

  const handleTrackSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (trackingNumber.trim()) {
      navigate(`/tracking?number=${encodeURIComponent(trackingNumber.trim())}`);
    }
  };

  const handleCalculateQuote = async (e: React.FormEvent) => {
    e.preventDefault();
    setQuoteLoading(true);
    try {
      const data = await parcelApi.quote({
        weight_kg: parseFloat(quoteWeight) || 1.0,
        length_cm: parseFloat(quoteLength) || 10.0,
        width_cm: parseFloat(quoteWidth) || 10.0,
        height_cm: parseFloat(quoteHeight) || 10.0,
        service_type: quoteService,
      });
      setQuoteResult(data);
    } catch (err) {
      console.error(err);
    } finally {
      setQuoteLoading(false);
    }
  };

  return (
    <div className="space-y-20 pb-20">
      {/* Hero Section: Warm Paper + Isometric Scene */}
      <section className="relative overflow-hidden pt-8 pb-16 lg:pt-14 bg-[var(--bg)] border-b border-[var(--border)]">
        <div className="max-w-7xl mx-auto px-4 sm:px-6">
          <div className="flex justify-end mb-4">
            <button
              type="button"
              onClick={() => setLang((prev) => (prev === 'en' ? 'ta' : 'en'))}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-medium bg-[var(--surface)] border border-[var(--border)] text-[var(--ink)] hover:border-[var(--accent)] cursor-pointer"
            >
              <Languages className="w-3.5 h-3.5 text-[var(--accent)]" />
              {lang === 'en' ? 'தமிழ்' : 'English'}
            </button>
          </div>
          <div className="text-center max-w-3xl mx-auto space-y-6">
            <span className="tag-pill">
              <span className="w-2 h-2 rounded-full bg-[var(--accent)] animate-pulse" />
              {copy.badge}
            </span>

            <h1 className="text-fluid-h1 font-heading font-semibold text-[var(--ink)] tracking-tight">
              {copy.heroTitle1} <br />
              <span className="text-[var(--accent)]">
                {copy.heroTitle2}
              </span>
            </h1>

            <p className="text-base sm:text-lg text-[var(--ink-muted)] leading-relaxed mx-auto max-w-2xl">
              {copy.heroDesc}
            </p>

            {/* Primary Customer Actions */}
            <div className="flex flex-wrap items-center justify-center gap-3 pt-1">
              <Link to="/book-parcel" className="btn-pill btn-pill-primary inline-flex items-center gap-1.5">
                <Package className="w-4 h-4" />
                {copy.bookParcel}
              </Link>
              <Link to="/tracking" className="btn-pill inline-flex items-center gap-1.5 bg-[var(--surface)] border border-[var(--border)] text-[var(--ink)] hover:border-[var(--accent)]">
                <Search className="w-4 h-4 text-[var(--accent)]" />
                {copy.trackParcel}
              </Link>
              <Link to="/parcels" className="btn-pill inline-flex items-center gap-1.5 bg-[var(--surface)] border border-[var(--border)] text-[var(--ink)] hover:border-[var(--accent)]">
                <MapPin className="w-4 h-4 text-[var(--accent)]" />
                {copy.viewShipments}
              </Link>
              <a href="#rate-check" className="btn-pill inline-flex items-center gap-1.5 bg-[var(--surface)] border border-[var(--border)] text-[var(--ink)] hover:border-[var(--accent)]">
                <Calculator className="w-4 h-4 text-[var(--accent)]" />
                {copy.checkAvailability}
              </a>
            </div>

            {/* Quick Track Input Bar */}
            <div className="pt-2 max-w-2xl mx-auto">
              <form
                onSubmit={handleTrackSubmit}
                className="flex items-center p-2 rounded-full bg-[var(--surface)] border border-[var(--border)] shadow-[var(--shadow)] focus-within:border-[var(--accent)] focus-within:ring-2 focus-within:ring-[var(--accent)] transition-all"
              >
                <div className="pl-3.5 text-[var(--ink-muted)]">
                  <Search className="w-5 h-5" />
                </div>
                <input
                  type="text"
                  value={trackingNumber}
                  onChange={(e) => setTrackingNumber(e.target.value)}
                  placeholder="Enter Tracking Number (e.g. LF-2026-948102)"
                  className="w-full px-3 py-3 text-sm sm:text-base bg-transparent border-none focus:outline-none text-[var(--ink)] font-mono font-medium placeholder:text-[var(--ink-subtle)]"
                />
                <button
                  type="submit"
                  className="btn-pill btn-pill-primary shrink-0"
                >
                  {copy.trackParcel}
                </button>
              </form>
            </div>
          </div>

          {/* Isometric Hero SVG Illustration */}
          <div className="mt-10 pt-4">
            <IsometricHeroScene />
          </div>
        </div>
      </section>

      {/* Active Region Coverage & Service Availability Checker */}
      <section id="service-coverage" className="max-w-7xl mx-auto px-4 sm:px-6">
        <div className="editorial-card p-6 sm:p-8 space-y-6">
          <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4 border-b border-[var(--border)] pb-5">
            <div>
              <span className="tag-pill mb-2">
                {lang === 'en' ? 'ACTIVE SERVICE REGION' : 'செயலில் உள்ள சேவை பகுதி'}
              </span>
              <h2 className="text-xl sm:text-2xl font-heading font-semibold text-[var(--ink)]">
                {lang === 'en'
                  ? 'Virudhunagar District Courier Network'
                  : 'விருதுநகர் மாவட்ட கூரியர் சேவை வலையமைப்பு'}
              </h2>
              <p className="text-xs sm:text-sm text-[var(--ink-muted)] mt-1 max-w-2xl">
                {lang === 'en'
                  ? 'Doorstep parcel pickup and verified OTP delivery across 11 major towns in Virudhunagar district. Additional districts across Tamil Nadu will open in future releases.'
                  : 'விருதுநகர் மாவட்டத்தின் 11 முக்கிய நகரங்களில் வீட்டு வாசல் பிக்கப் மற்றும் பாதுகாப்பான OTP டெலிவரி சேவை. பிற தமிழ்நாடு மாவட்டங்கள் விரைவில் இணைக்கப்படும்.'}
              </p>
            </div>
            <form onSubmit={handleCheckServiceability} className="flex items-center gap-2 w-full lg:w-auto">
              <input
                type="text"
                value={serviceQuery}
                onChange={(e) => setServiceQuery(e.target.value)}
                placeholder={lang === 'en' ? 'Enter PIN (e.g. 626123) or town...' : 'பின் குறியீடு அல்லது நகரம்...'}
                className="px-3.5 py-2.5 rounded-full border border-[var(--border)] bg-[var(--surface)] text-sm text-[var(--ink)] min-w-[230px] focus:outline-none focus:border-[var(--accent)]"
              />
              <button type="submit" disabled={serviceChecking} className="btn-pill btn-pill-primary shrink-0">
                {serviceChecking ? '...' : copy.checkAvailability}
              </button>
            </form>
          </div>

          {serviceCheckResult && (
            <div
              className={`p-3.5 rounded-xl border text-xs sm:text-sm ${
                serviceCheckResult.serviceable
                  ? 'bg-emerald-50 border-emerald-200 text-emerald-900'
                  : 'bg-amber-50 border-amber-200 text-amber-900'
              }`}
            >
              {serviceCheckResult.serviceable
                ? lang === 'en'
                  ? `Serviceable inside ${serviceCheckResult.district_name || 'Virudhunagar'} district (${serviceCheckResult.resolved_locality || ''} ${serviceCheckResult.resolved_pincode || ''}). Ready for doorstep pickup and delivery.`
                  : `${serviceCheckResult.district_name || 'விருதுநகர்'} மாவட்டத்தில் சேவை கிடைக்கிறது.`
                : lang === 'ta' && serviceCheckResult.message_ta
                  ? serviceCheckResult.message_ta
                  : serviceCheckResult.message_en ||
                    'LogiFlows currently provides courier services within Virudhunagar district. Additional districts will be introduced in future releases.'}
            </div>
          )}

          <div className="flex flex-wrap gap-2">
            {(
              regionSummary?.supported_localities || [
                { name: 'Virudhunagar', postcode: '626001' },
                { name: 'Sivakasi', postcode: '626123' },
                { name: 'Rajapalayam', postcode: '626117' },
                { name: 'Srivilliputhur', postcode: '626125' },
                { name: 'Sattur', postcode: '626203' },
                { name: 'Aruppukkottai', postcode: '626101' },
                { name: 'Kariapatti', postcode: '626106' },
                { name: 'Tiruchuli', postcode: '626129' },
                { name: 'Watrap', postcode: '626132' },
                { name: 'Vembakottai', postcode: '626128' },
                { name: 'Narikudi', postcode: '626607' },
              ]
            ).map((loc: any) => (
              <button
                key={loc.name}
                type="button"
                onClick={() => {
                  setServiceQuery(loc.name);
                  regionsApi.checkServiceability({ city: loc.name }).then(setServiceCheckResult).catch(() => {});
                }}
                className="px-3 py-1.5 rounded-full bg-[var(--surface-2)] border border-[var(--border)] text-xs font-medium text-[var(--ink)] hover:border-[var(--accent)] cursor-pointer"
              >
                {loc.name} <span className="font-mono text-[10px] text-[var(--ink-muted)]">· {loc.postcode}</span>
              </button>
            ))}
          </div>
        </div>
      </section>

      {/* Simple 6-Step Customer Service Explanation */}
      <section className="max-w-7xl mx-auto px-4 sm:px-6">
        <div className="text-center max-w-2xl mx-auto mb-8">
          <span className="tag-pill mb-2">
            {copy.stepsEyebrow}
          </span>
          <h2 className="text-fluid-h2 font-heading font-semibold text-[var(--ink)]">
            {copy.stepsTitle}
          </h2>
          <p className="text-sm text-[var(--ink-muted)] mt-2">
            {copy.stepsDesc}
          </p>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-5">
          {copy.steps.map((step, idx) => {
            const StepIcons = [Package, UserCheck, MapPin, Truck, ArrowRight, ShieldCheck];
            const Icon = StepIcons[idx] || CheckCircle2;
            return (
              <div
                key={step.num}
                className="editorial-card p-5 flex items-start gap-4 hover:border-[var(--accent)] transition-colors"
              >
                <div className="w-10 h-10 rounded-xl bg-[var(--accent)]/10 border border-[var(--accent)]/25 flex items-center justify-center shrink-0">
                  <Icon className="w-5 h-5 text-[var(--accent)]" />
                </div>
                <div>
                  <span className="text-[11px] font-mono font-bold text-[var(--accent)] uppercase">
                    Step {step.num}
                  </span>
                  <h3 className="font-heading font-semibold text-base text-[var(--ink)] mt-0.5">
                    {step.title}
                  </h3>
                  <p className="text-xs text-[var(--ink-muted)] leading-relaxed mt-1">
                    {step.desc}
                  </p>
                </div>
              </div>
            );
          })}
        </div>
      </section>

      {/* Instant Shipping Rate Calculator & Feature Grid */}
      <section id="rate-check" className="max-w-7xl mx-auto px-4 sm:px-6">
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-10 items-start">
          {/* Rate Calculator */}
          <div className="lg:col-span-5 card-warm">
            <div className="flex items-center gap-3 mb-6 pb-4 border-b border-[var(--border)]">
              <div className="p-3 rounded-full bg-[var(--accent-subtle)] text-[var(--accent)] border border-[var(--border)]">
                <Calculator className="w-5 h-5" />
              </div>
              <div>
                <h3 className="text-xl font-heading font-semibold text-[var(--ink)]">Live Rate Calculator</h3>
                <p className="text-xs text-[var(--ink-muted)]">Calculate charges by weight and volumetric dimensions</p>
              </div>
            </div>

            <form onSubmit={handleCalculateQuote} className="space-y-4">
              <div>
                <label className="block text-xs font-mono font-semibold uppercase text-[var(--ink-muted)] mb-1.5">
                  Weight (kg)
                </label>
                <input
                  type="number"
                  step="0.1"
                  min="0.1"
                  value={quoteWeight}
                  onChange={(e) => setQuoteWeight(e.target.value)}
                  className="w-full px-4 py-2.5 rounded-[10px] border border-[var(--border)] bg-[var(--surface)] text-[var(--ink)] text-sm focus:outline-none focus:border-[var(--accent)] focus:ring-2 focus:ring-[var(--accent)]"
                />
              </div>

              <div className="grid grid-cols-3 gap-3">
                <div>
                  <label className="block text-[11px] font-mono font-semibold uppercase text-[var(--ink-muted)] mb-1">Length (cm)</label>
                  <input
                    type="number"
                    value={quoteLength}
                    onChange={(e) => setQuoteLength(e.target.value)}
                    className="w-full px-3 py-2 rounded-[10px] border border-[var(--border)] bg-[var(--surface)] text-[var(--ink)] text-sm focus:outline-none focus:border-[var(--accent)]"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-mono font-semibold uppercase text-[var(--ink-muted)] mb-1">Width (cm)</label>
                  <input
                    type="number"
                    value={quoteWidth}
                    onChange={(e) => setQuoteWidth(e.target.value)}
                    className="w-full px-3 py-2 rounded-[10px] border border-[var(--border)] bg-[var(--surface)] text-[var(--ink)] text-sm focus:outline-none focus:border-[var(--accent)]"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-mono font-semibold uppercase text-[var(--ink-muted)] mb-1">Height (cm)</label>
                  <input
                    type="number"
                    value={quoteHeight}
                    onChange={(e) => setQuoteHeight(e.target.value)}
                    className="w-full px-3 py-2 rounded-[10px] border border-[var(--border)] bg-[var(--surface)] text-[var(--ink)] text-sm focus:outline-none focus:border-[var(--accent)]"
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-mono font-semibold uppercase text-[var(--ink-muted)] mb-1.5">
                  Service Tier
                </label>
                <select
                  value={quoteService}
                  onChange={(e) => setQuoteService(e.target.value)}
                  className="w-full px-4 py-2.5 rounded-[10px] border border-[var(--border)] bg-[var(--surface)] text-[var(--ink)] text-sm focus:outline-none focus:border-[var(--accent)]"
                >
                  <option value="STANDARD">Standard Delivery (3-5 Days)</option>
                  <option value="EXPRESS">Express Priority (2 Days)</option>
                  <option value="OVERNIGHT">Overnight Cargo (1 Day)</option>
                  <option value="SAME_DAY">Same Day Courier (Immediate)</option>
                </select>
              </div>

              <button
                type="submit"
                disabled={quoteLoading}
                className="w-full btn-pill btn-pill-primary mt-2"
              >
                {quoteLoading ? 'Calculating...' : 'Calculate Estimate'}
              </button>
            </form>

            {quoteResult && (
              <div className="mt-6 p-4 rounded-[10px] bg-[var(--surface-2)]/80 border border-[var(--border)] space-y-2 text-sm">
                <div className="flex justify-between text-[var(--ink-muted)]">
                  <span>Chargeable Weight:</span>
                  <span className="font-semibold text-[var(--ink)]">{quoteResult.chargeable_weight_kg} kg</span>
                </div>
                <div className="flex justify-between text-[var(--ink-muted)]">
                  <span>Base & Distance Rate:</span>
                  <span>₹{quoteResult.base_charge + quoteResult.weight_charge}</span>
                </div>
                <div className="flex justify-between text-[var(--ink-muted)]">
                  <span>GST (18%):</span>
                  <span>₹{quoteResult.tax_amount}</span>
                </div>
                <div className="pt-2 border-t border-[var(--border)] flex justify-between items-center text-[var(--ink)] font-bold text-base">
                  <span>Total Estimated Charge:</span>
                  <span className="text-xl font-heading font-semibold text-[var(--accent)]">₹{quoteResult.total_charge}</span>
                </div>
                <p className="text-[11px] text-[var(--ink-subtle)] text-center pt-1 font-mono">
                  Estimated transit window: {quoteResult.estimated_delivery_days} business days
                </p>
              </div>
            )}
          </div>

          {/* Platform Capabilities */}
          <div className="lg:col-span-7 space-y-6">
            <div>
              <span className="tag-pill mb-2">
                CORE CAPABILITIES
              </span>
              <h2 className="text-fluid-h2 font-heading font-semibold text-[var(--ink)] tracking-tight">
                Logistics Architecture Built for End-to-End Reliability
              </h2>
              <p className="text-[var(--ink-muted)] mt-2">
                Designed to handle complex multi-branch routing, last-mile deliveries, and physical chain-of-custody validation.
              </p>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div className="card-warm card-warm-interactive space-y-2.5">
                <IsometricNodeIcon type="hub" size={44} />
                <h4 className="font-heading font-semibold text-base text-[var(--ink)]">Branch Geolocation Hubs</h4>
                <p className="text-xs text-[var(--ink-muted)] leading-relaxed">
                  Map-integrated physical hubs tracking inward/outward freight flow with coordinate-accurate spatial visualization.
                </p>
              </div>

              <div className="card-warm card-warm-interactive space-y-2.5">
                <IsometricNodeIcon type="lock" size={44} />
                <h4 className="font-heading font-semibold text-base text-[var(--ink)]">QR Chain-of-Custody</h4>
                <p className="text-xs text-[var(--ink-muted)] leading-relaxed">
                  Every handoff is verified with secure QR scans, recording agent timestamp, branch coordinates, and state validation.
                </p>
              </div>

              <div className="card-warm card-warm-interactive space-y-2.5">
                <IsometricNodeIcon type="truck" size={44} />
                <h4 className="font-heading font-semibold text-base text-[var(--ink)]">Fleet & Vehicle Dispatch</h4>
                <p className="text-xs text-[var(--ink-muted)] leading-relaxed">
                  Manage trucks, vans, and bikes with payload capacity checks, driver assignments, and maintenance logs.
                </p>
              </div>

              <div className="card-warm card-warm-interactive space-y-2.5">
                <IsometricNodeIcon type="route" size={44} />
                <h4 className="font-heading font-semibold text-base text-[var(--ink)]">Route Optimization</h4>
                <p className="text-xs text-[var(--ink-muted)] leading-relaxed">
                  Constraint-aware TSP algorithms sequencing deliveries to minimize transit hours and vehicle fuel burn.
                </p>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Role Demonstration Quick Access Card */}
      <section className="max-w-7xl mx-auto px-4 sm:px-6">
        <div className="card-warm bg-[var(--surface-2)]/60 border border-[var(--border)] p-8 sm:p-10 space-y-6">
          <div className="max-w-2xl">
            <h3 className="text-2xl font-heading font-semibold text-[var(--ink)]">Try LogiFlows Across Any Role</h3>
            <p className="text-xs sm:text-sm text-[var(--ink-muted)] mt-1.5 leading-relaxed">
              LogiFlows comes pre-seeded with realistic operational data. Use our 1-click login buttons on the Sign In page to explore the system from any persona:
            </p>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-3 pt-2">
            <div className="p-4 rounded-[10px] bg-[var(--surface)] border border-[var(--border)] space-y-1 shadow-[var(--shadow-sm)]">
              <span className="text-[10px] uppercase font-mono font-bold text-[var(--accent)]">System Admin</span>
              <p className="text-sm font-semibold text-[var(--ink)]">Super Admin</p>
              <p className="text-xs text-[var(--ink-muted)]">Global control & orgs</p>
            </div>
            <div className="p-4 rounded-[10px] bg-[var(--surface)] border border-[var(--border)] space-y-1 shadow-[var(--shadow-sm)]">
              <span className="text-[10px] uppercase font-mono font-bold text-[var(--accent)]">HQ Operations</span>
              <p className="text-sm font-semibold text-[var(--ink)]">Org Admin</p>
              <p className="text-xs text-[var(--ink-muted)]">Branches & employees</p>
            </div>
            <div className="p-4 rounded-[10px] bg-[var(--surface)] border border-[var(--border)] space-y-1 shadow-[var(--shadow-sm)]">
              <span className="text-[10px] uppercase font-mono font-bold text-[var(--accent-2)]">Hub Operations</span>
              <p className="text-sm font-semibold text-[var(--ink)]">Branch Manager</p>
              <p className="text-xs text-[var(--ink-muted)]">Dispatches & local hub</p>
            </div>
            <div className="p-4 rounded-[10px] bg-[var(--surface)] border border-[var(--border)] space-y-1 shadow-[var(--shadow-sm)]">
              <span className="text-[10px] uppercase font-mono font-bold text-[var(--accent-2)]">Field Operations</span>
              <p className="text-sm font-semibold text-[var(--ink)]">Delivery Agent</p>
              <p className="text-xs text-[var(--ink-muted)]">QR scans & deliveries</p>
            </div>
            <div className="p-4 rounded-[10px] bg-[var(--surface)] border border-[var(--border)] space-y-1 shadow-[var(--shadow-sm)]">
              <span className="text-[10px] uppercase font-mono font-bold text-[var(--ink-muted)]">Customer</span>
              <p className="text-sm font-semibold text-[var(--ink)]">Retail User</p>
              <p className="text-xs text-[var(--ink-muted)]">Bookings &amp; tracking</p>
            </div>
          </div>
        </div>
      </section>

      {/* Supported Demo Courier Companies in Virudhunagar (§23) */}
      <section className="max-w-7xl mx-auto px-4 sm:px-6 space-y-6">
        <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-2">
          <div>
            <span className="tag-pill mb-2">VIRUDHUNAGAR NETWORK DIRECTORY</span>
            <h2 className="text-fluid-h2 font-heading font-semibold text-[var(--ink)]">
              Active Prototype Courier Partners
            </h2>
            <p className="text-xs sm:text-sm text-[var(--ink-muted)] mt-1">
              Clearly labelled demonstration organizations pre-configured for local district pickup, branch sorting, and last-mile delivery.
            </p>
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          {[
            {
              name: 'Vaigai Express Cargo',
              hub: 'Central Hub & Western Manufacturing Belt',
              services: 'Same-Day Document & Commercial Cargo',
            },
            {
              name: 'Sattur Heritage Couriers',
              hub: 'Southern NH44 & Eastern Highway Zone',
              services: 'Standard Doorstep Parcel & COD Delivery',
            },
            {
              name: 'Pothigai Hills Logistics',
              hub: 'Western Ghats & Valley Corridor Zones',
              services: 'Express Inter-Town Branch & Hub Linehaul',
            },
          ].map((partner) => (
            <div key={partner.name} className="card-warm flex flex-col justify-between gap-3">
              <div className="space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <span className="inline-flex items-center gap-1.5 text-xs font-mono font-bold text-[var(--accent)]">
                    <Building2 className="w-4 h-4" />
                    DEMO PARTNER
                  </span>
                </div>
                <h3 className="font-heading font-semibold text-base text-[var(--ink)]">{partner.name}</h3>
                <p className="text-xs text-[var(--ink-muted)]">{partner.services}</p>
              </div>
              <div className="pt-2 border-t border-[var(--border)] text-[11px] font-mono text-[var(--ink-muted)]">
                Coverage: {partner.hub}
              </div>
            </div>
          ))}
        </div>
      </section>

      {/* Customer FAQ Accordion (§23) */}
      <section className="max-w-4xl mx-auto px-4 sm:px-6 space-y-4">
        <div className="text-center space-y-1">
          <span className="tag-pill">CUSTOMER SUPPORT</span>
          <h2 className="text-fluid-h2 font-heading font-semibold text-[var(--ink)]">
            Frequently Asked Questions
          </h2>
        </div>

        <div className="space-y-2.5">
          {[
            {
              q: 'Which towns and pincodes are currently supported?',
              a: 'LogiFlows is currently active exclusively across 11 verified locations in Virudhunagar district: Virudhunagar (626001), Sivakasi (626123), Rajapalayam (626117), Srivilliputhur (626125), Sattur (626203), Aruppukkottai (626101), Kariapatti (626106), Tiruchuli (626129), Watrap (626132), Vembakottai (626128), and Narikudi (626607).',
            },
            {
              q: 'How is parcel handover verified at pickup and delivery?',
              a: 'Every parcel is assigned a unique QR verification code at booking. Pickup agents scan the parcel QR upon collection, and the final recipient confirms delivery with a private one-time code (OTP) and digital signature.',
            },
            {
              q: 'When will other Tamil Nadu districts become active?',
              a: 'Adjacent districts such as Madurai, Thoothukudi, and Tenkasi are modeled in the regional architecture and will be activated district-by-district in upcoming operational releases.',
            },
          ].map((item, idx) => {
            const isOpen = openFaqIdx === idx;
            return (
              <div key={item.q} className="rounded-xl border border-[var(--border)] bg-[var(--surface)] overflow-hidden">
                <button
                  type="button"
                  onClick={() => setOpenFaqIdx(isOpen ? null : idx)}
                  aria-expanded={isOpen}
                  className="w-full px-5 py-4 text-left flex items-center justify-between gap-3 font-medium text-sm text-[var(--ink)] hover:bg-[var(--surface-2)] transition-colors cursor-pointer"
                >
                  <span>{item.q}</span>
                  <ChevronDown className={`w-4 h-4 shrink-0 transition-transform ${isOpen ? 'rotate-180 text-[var(--accent)]' : 'text-[var(--ink-muted)]'}`} />
                </button>
                {isOpen && (
                  <div className="px-5 pb-4 text-xs sm:text-sm text-[var(--ink-muted)] leading-relaxed border-t border-[var(--border)] pt-3">
                    {item.a}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </section>
    </div>
  );
};
