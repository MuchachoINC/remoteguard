local ReplicatedStorage = game:GetService("ReplicatedStorage")
local t = require(ReplicatedStorage.Packages.t)
local EquipRemote = ReplicatedStorage.Remotes.EquipSlot
local lastFired = {}
local equipped = {}

EquipRemote.OnServerEvent:Connect(function(player, slot)
	if not t.integer(slot) then
		return
	end
	if lastFired[player] and os.clock() - lastFired[player] < 1 then
		return
	end
	lastFired[player] = os.clock()
	equipped[player] = slot + 1
end)
