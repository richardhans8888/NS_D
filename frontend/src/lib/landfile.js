import { kml } from '@tmcw/togeojson'
import JSZip from 'jszip'
import shp from 'shpjs'
import turfArea from '@turf/area'

export const LAND_ACCEPT = '.zip,.shp,.kml,.kmz,.geojson,.json'

/** Collect every polygon in any GeoJSON object into one Polygon / MultiPolygon. */
export function geometryFromGeoJSON(gj) {
  const polys = []
  const take = (g) => {
    if (!g) return
    if (Array.isArray(g)) return g.forEach(take)
    if (g.type === 'Polygon') polys.push(g.coordinates)
    else if (g.type === 'MultiPolygon') polys.push(...g.coordinates)
    else if (g.type === 'GeometryCollection') g.geometries.forEach(take)
    else if (g.type === 'Feature') take(g.geometry)
    else if (g.type === 'FeatureCollection') g.features.forEach(take)
  }
  take(gj)
  const clean = polys.map((p) => [p[0].map((c) => [c[0], c[1]])])
  if (!clean.length) return null
  return clean.length === 1 ? { type: 'Polygon', coordinates: clean[0] } : { type: 'MultiPolygon', coordinates: clean }
}

function firstProps(gj) {
  const fs = Array.isArray(gj) ? gj.flatMap((x) => x.features || []) : gj?.features || (gj?.type === 'Feature' ? [gj] : [])
  return { count: fs.length, props: fs[0]?.properties || {} }
}

const PICK = [
  ['owner', /pemilik|owner|nama_?pem|pemegang|company|perusahaan/i],
  ['certificate', /^nib$|sertifikat|no_?hak|nomor_?hak|certificate|no_?sert|^hak$/i],
  ['village', /desa|kelurahan|village/i],
  ['district', /kecamatan|district/i],
  ['regency', /kabupaten|^kab|kota|regency|city/i],
  ['province', /provinsi|^prov|province/i],
  ['name', /^nama$|^name$|nama_?lahan|land_?name|blok|parcel/i],
]

/** Guess land details from the file's attribute table (BPN shapefiles, KML ExtendedData, GeoJSON props). */
export function guessDetails(props) {
  const out = {}
  for (const [field, re] of PICK) {
    const k = Object.keys(props).find((x) => re.test(x) && props[x] != null && String(props[x]).trim())
    if (k) out[field] = String(props[k]).trim()
  }
  return out
}

export async function readLandFile(file) {
  const name = file.name.toLowerCase()
  let gj
  if (name.endsWith('.zip')) {
    gj = await shp(await file.arrayBuffer())
  } else if (name.endsWith('.shp')) {
    throw new Error('Upload the shapefile as a .zip that also contains the .dbf, .shx and .prj files.')
  } else if (name.endsWith('.kmz')) {
    const zip = await JSZip.loadAsync(await file.arrayBuffer())
    const k = Object.values(zip.files).find((f) => f.name.toLowerCase().endsWith('.kml'))
    if (!k) throw new Error('No .kml found inside the .kmz file.')
    gj = kml(new DOMParser().parseFromString(await k.async('string'), 'text/xml'))
  } else if (name.endsWith('.kml')) {
    gj = kml(new DOMParser().parseFromString(await file.text(), 'text/xml'))
  } else {
    gj = JSON.parse(await file.text())
  }
  const geometry = geometryFromGeoJSON(gj)
  if (!geometry) throw new Error('No land polygon found in this file. It may contain only points or lines.')
  const xs = (geometry.type === 'Polygon' ? [geometry.coordinates] : geometry.coordinates).flatMap((p) => p[0])
  if (xs.some(([x, y]) => Math.abs(x) > 180 || Math.abs(y) > 90)) {
    throw new Error('The coordinates are not in latitude/longitude. Include the .prj file in the zip so the projection can be read.')
  }
  const { count, props } = firstProps(gj)
  const ha = turfArea(geometry) / 1e4
  return { geometry, ha, features: count, props, details: guessDetails(props), fileName: file.name }
}
