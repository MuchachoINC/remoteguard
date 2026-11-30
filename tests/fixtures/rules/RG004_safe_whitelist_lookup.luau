local ReplicatedStorage = game:GetService("ReplicatedStorage")
local SpawnRemote = ReplicatedStorage.Remotes.SpawnObject
local cooldown = {}
local ALLOWED = { crate = "Part", barrel = "MeshPart" }

SpawnRemote.OnServerEvent:Connect(function(player, kind)
	if type(kind) ~= "string" then
		return
	end
	if cooldown[player] and os.clock() - cooldown[player] < 1 then
		return
	end
	cooldown[player] = os.clock()
	local className = ALLOWED[kind]
	if not className then
		return
	end
	local obj = Instance.new(className)
	obj.Parent = workspace
end)
