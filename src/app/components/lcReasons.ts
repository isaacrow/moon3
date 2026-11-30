// Why a suggested LC link scored as it did (lcWorks.tsx scoreCandidate), in English and Arabic.
export const REASONS: Record<string, [string, string]> = {
  'same LCCN': ['same LCCN', 'رقم LCCN نفسه'], title: ['title', 'العنوان'], 'title in part': ['title in part', 'جزء من العنوان'],
  contributor: ['contributor', 'المؤلف'], 'contributor in part': ['contributor in part', 'جزء من اسم المؤلف'], 'other contributor': ['another contributor', 'مؤلف آخر'],
  language: ['language', 'اللغة'], year: ['year', 'السنة'], 'other language': ['another language', 'لغة أخرى'], selections: ['selections', 'مختارات'],
  dates: ['dates of the person', 'تواريخ الشخص'], 'other dates': ['other dates: another person', 'تواريخ أخرى: شخص آخر'], 'title only': ['title only', 'العنوان وحده'],
};
