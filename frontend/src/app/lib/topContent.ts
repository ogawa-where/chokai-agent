// Static photo metadata and translated content references for the public TOP page.
export const topPhotos = {
  kisakata: {
    src: "/images/top/kisakata-1600.webp",
    width: 1600,
    height: 900,
    subject: "top.photo_kisakata",
    author: "らんで",
    license: "CC BY 4.0",
    licenseUrl: "https://creativecommons.org/licenses/by/4.0/",
    commonsPage:
      "https://commons.wikimedia.org/wiki/File:Kisakata_to_Ty%C3%B4kaisan1.jpg",
    srcSet: "/images/top/kisakata-800.webp 800w, /images/top/kisakata-1600.webp 1600w",
  },
  mototaki: {
    src: "/images/top/mototaki-800.webp",
    width: 800,
    height: 600,
    subject: "top.photo_mototaki",
    author: "Hiroaki Kaneko",
    license: "CC BY-SA 3.0",
    licenseUrl: "https://creativecommons.org/licenses/by-sa/3.0/",
    commonsPage:
      "https://commons.wikimedia.org/wiki/File:%E5%85%83%E6%BB%9D%E4%BC%8F%E6%B5%81%E6%B0%B4%E3%81%A8%E6%9C%A8%E6%BC%8F%E3%82%8C%E6%97%A5_(Mototaki_Fukuryu-sui_waterfalls)_23_Aug,_2014_-_panoramio.jpg",
  },
  maruike: {
    src: "/images/top/maruike-800.webp",
    width: 800,
    height: 600,
    subject: "top.photo_maruike",
    author: "Hiroaki Kaneko",
    license: "CC BY-SA 3.0",
    licenseUrl: "https://creativecommons.org/licenses/by-sa/3.0/",
    commonsPage:
      "https://commons.wikimedia.org/wiki/File:%E9%9D%92%E3%81%84%E6%B0%B4%E3%82%92%E6%B9%9B%E3%81%88%E3%81%9F%E4%B8%B8%E6%B1%A0%E6%A7%98_(Maruike-sama_pond)_23_Aug,_2014_-_panoramio.jpg",
  },
  chokaiko: {
    src: "/images/top/chokaiko-800.webp",
    width: 800,
    height: 533,
    subject: "top.photo_chokaiko",
    author: "yari hotaka",
    license: "CC BY 2.0",
    licenseUrl: "https://creativecommons.org/licenses/by/2.0/",
    commonsPage: "https://commons.wikimedia.org/wiki/File:Lake_Chokai_(19498874938).jpg",
  },
  hottai: {
    src: "/images/top/hottai-800.webp",
    width: 800,
    height: 600,
    subject: "top.photo_hottai",
    author: "Douglas Perkins",
    license: "CC BY 4.0",
    licenseUrl: "https://creativecommons.org/licenses/by/4.0/",
    commonsPage: "https://commons.wikimedia.org/wiki/File:Hottai_no_Taki_02.jpg",
  },
  winter: {
    src: "/images/top/winter-snow-1600.webp",
    width: 1600,
    height: 1200,
    subject: "top.photo_winter",
    author: "Douglas P. Perkins",
    license: "CC BY 3.0",
    licenseUrl: "https://creativecommons.org/licenses/by/3.0/",
    commonsPage: "https://commons.wikimedia.org/wiki/File:MtChokaiFromOkojoland.jpg",
    srcSet:
      "/images/top/winter-snow-800.webp 800w, /images/top/winter-snow-1600.webp 1600w",
  },
} as const;

export const topAreas = [
  {
    id: "kisakata_nakajimadai",
    photo: topPhotos.mototaki,
    name: "top.area_kisakata",
    body: "top.area_kisakata_body",
    alt: "top.area_kisakata_alt",
    acts: "top.area_kisakata_acts",
  },
  {
    id: "yuza",
    photo: topPhotos.maruike,
    name: "top.area_yuza",
    body: "top.area_yuza_body",
    alt: "top.area_yuza_alt",
    acts: "top.area_yuza_acts",
  },
  {
    id: "hokodate_blueline",
    photo: topPhotos.chokaiko,
    name: "top.area_hokodate",
    body: "top.area_hokodate_body",
    alt: "top.area_hokodate_alt",
    acts: "top.area_hokodate_acts",
  },
  {
    id: "yashima_haraigawa",
    photo: topPhotos.hottai,
    name: "top.area_yashima",
    body: "top.area_yashima_body",
    alt: "top.area_yashima_alt",
    acts: "top.area_yashima_acts",
  },
] as const;
