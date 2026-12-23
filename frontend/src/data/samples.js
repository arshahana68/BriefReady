export const SAMPLE_REQUESTS = [
  {
    id: "ecommerce",
    label: "E-commerce Website",
    text: "Build a modern e-commerce website with payment functionality. Complete it ASAP.",
  },
  {
    id: "student-ms",
    label: "Student Management System",
    text: "Create a student management system with login, attendance tracking and a dashboard.",
  },
  {
    id: "photographer",
    label: "Photographer Portfolio",
    text: "Develop a portfolio website for a photographer with an image gallery and contact form.",
  },
];

export const LANDING_PREVIEW_SAMPLES = [
  {
    id: "ecommerce",
    label: "E-commerce Request",
    request: "Build a modern e-commerce website with payment functionality. Complete it ASAP.",
    confirmed: [
      {
        name: "E-commerce website",
        evidence: "e-commerce website",
        explanation: "Explicitly requested as the primary web product.",
      },
      {
        name: "Payment functionality",
        evidence: "payment functionality",
        explanation: "Explicitly requested as a required core capability.",
      },
    ],
    unclear: [
      {
        name: "Vague visual style ('modern')",
        evidence: "modern",
        explanation: "Subjective term lacking design references or brand guidelines.",
      },
      {
        name: "Ambiguous urgency ('ASAP')",
        evidence: "ASAP",
        explanation: "Urgency without a specific launch date or milestone schedule.",
      },
    ],
    missing: [
      {
        name: "Payment Gateway & Currencies",
        explanation: "Stripe, Razorpay, PayPal, and supported currencies were not supplied.",
      },
      {
        name: "Product Catalog & Page Count",
        explanation: "Number of products, categories, and pages were not supplied.",
      },
    ],
    questions: [
      "Which payment gateway (e.g., Stripe, Razorpay, PayPal) should be integrated?",
      "How many pages and products are expected for Version 1?",
      "Can you share reference websites for the 'modern' style you expect?",
      "What is your exact target delivery date?",
    ],
  },
  {
    id: "student-ms",
    label: "Student Management System",
    request: "Create a student management system with login, attendance tracking and a dashboard.",
    confirmed: [
      {
        name: "Student management system",
        evidence: "student management system",
        explanation: "Core platform explicitly requested by the client.",
      },
      {
        name: "Login, Attendance tracking, Dashboard",
        evidence: "login, attendance tracking and a dashboard",
        explanation: "Three explicit functional modules listed in the request.",
      },
    ],
    unclear: [
      {
        name: "Unspecified dashboard scope",
        evidence: "dashboard",
        explanation: "Requested without specifying target KPIs, charts, or user views.",
      },
    ],
    missing: [
      {
        name: "User Roles & Permissions",
        explanation: "Admin, teacher, student, or parent role separation was not supplied.",
      },
      {
        name: "Timeline & Tech Stack",
        explanation: "Target delivery date and hosting/platform details were not supplied.",
      },
    ],
    questions: [
      "Which user roles (Admin, Teacher, Student, Parent) need login access?",
      "What metrics and reports should appear on the dashboard?",
      "How should attendance be recorded (daily, per-subject, CSV export)?",
      "What is your target launch date and budget range?",
    ],
  },
  {
    id: "photographer",
    label: "Photographer Portfolio",
    request: "Develop a portfolio website for a photographer with an image gallery and contact form.",
    confirmed: [
      {
        name: "Portfolio website for a photographer",
        evidence: "portfolio website for a photographer",
        explanation: "Explicit deliverable and target profession.",
      },
      {
        name: "Image gallery & Contact form",
        evidence: "image gallery and contact form",
        explanation: "Two explicit features specified in the client message.",
      },
    ],
    unclear: [
      {
        name: "Gallery upload workflow",
        evidence: "image gallery",
        explanation: "Unclear if photos are static or managed via an admin CMS.",
      },
    ],
    missing: [
      {
        name: "Media Volume & Photo Ownership",
        explanation: "Number of albums, resolution, and asset delivery timeline were not supplied.",
      },
      {
        name: "Contact Form Routing & Fields",
        explanation: "Required fields and destination email/CRM were not supplied.",
      },
    ],
    questions: [
      "Do you need an admin dashboard to upload and organize new photos yourself?",
      "How many galleries or photos should be showcased at launch?",
      "Which fields should the contact form collect, and where should inquiries go?",
      "Do you already have a domain, hosting, and brand style guide?",
    ],
  },
];
