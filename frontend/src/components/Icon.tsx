import {
  ArrowDownToLine, ArrowUpFromLine, BadgeCheck, Bell, Briefcase, Building2, CalendarDays, Calculator, Camera, Car, ChartColumn, Check,
  ChevronRight, CircleAlert, CircleCheck, CircleHelp, CircleSlash, ClipboardList, Clock, DoorOpen, Factory, FileText, FolderOpen,
  Footprints, Forklift, HandHelping, Handshake, HardHat, Hourglass, House, IdCard, Image, Inbox, KeyRound, Link2, Lock, MapPin, Menu, MessageCircle,
  Package, PackageOpen, Paperclip, Radio, Recycle, RefreshCw, ScanLine, Scale, Search, Settings, Shield, Smartphone, Tag, ThumbsUp,
  TrafficCone, TrendingDown, TrendingUp, TriangleAlert, Truck, User, Users, Wrench, X, Zap, type LucideIcon,
} from "lucide-react";

/** Every icon of the app, by meaning. One line style everywhere (Lucide, ISC licence). */
const ICONS = {
  home: House, gate: Shield, stock: Package, truck: Truck, bell: Bell, scale: Scale, wrench: Wrench, alert: TriangleAlert,
  search: Search, settings: Settings, user: User, users: Users, factory: Factory, tag: Tag, live: Radio, clock: Clock, calendar: CalendarDays,
  check: Check, done: CircleCheck, verified: BadgeCheck, wait: Hourglass, stop: CircleSlash, info: CircleAlert, help: CircleHelp, close: X,
  in: ArrowDownToLine, out: ArrowUpFromLine, door: DoorOpen, worker: HardHat, car: Car, walk: Footprints, camera: Camera, image: Image,
  file: FileText, clip: Paperclip, list: ClipboardList, chart: ChartColumn, calc: Calculator, inbox: Inbox, open: PackageOpen, forklift: Forklift,
  lock: Lock, key: KeyRound, id: IdCard, pin: MapPin, chat: MessageCircle, link: Link2, building: Building2, folder: FolderOpen, meeting: Handshake,
  briefcase: Briefcase, recycle: Recycle, sync: RefreshCw, scan: ScanLine, phone: Smartphone, thumb: ThumbsUp, cone: TrafficCone, hand: HandHelping,
  up: TrendingUp, down: TrendingDown, bolt: Zap, next: ChevronRight, menu: Menu,
} satisfies Record<string, LucideIcon>;

export type IconName = keyof typeof ICONS;

export function Icon({ n, className }: { n: IconName; className?: string }) {
  const L = ICONS[n];
  return <L className={`i ${className ?? ""}`} aria-hidden focusable={false} />;
}
